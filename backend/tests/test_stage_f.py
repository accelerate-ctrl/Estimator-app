"""Stage F — the QA refinements (PLAN.md §15).

Each test names the finding it closes. The database is still an exact copy of
the source throughout: nothing here writes a GSIM row.
"""
from conftest import TESTER, make_estimate

# the fifteen delivery activities the prototype left unbound, classified inside
# Groups that carry an approved bridge (SERVICE_ACTIVITY since migration 0007;
# migration 0009 makes NO_CAPABILITY_LINK govern the same way)
FIFTEEN = ("SI-AGF-009", "SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-AGF-016",
           "SI-MC-001", "SI-MC-017", "SI-MC-041", "SI-MC-046", "SI-MC-051", "SI-MC-055",
           "SI-MCN-019", "SI-MCN-027", "SI-MS-003", "SI-PERS-025")


# ---- F-01: a classification of either kind governs inheritance ---------------

def test_an_approved_no_capability_link_keeps_the_item_off_the_capability_rail(client, conn, approved):
    # The offering rail is the direct, reviewed decision since migration 0016
    # and no longer follows the capability classification: three of these
    # fifteen are productised under Agentic Workforce by the v5.2 reference
    # (workshops, readout, readiness — pending ruling R3); the rest are
    # delivery services, enabling or gap items, which carry no offering.
    for si_id in FIFTEEN:
        caps = client.get(f"/api/scope-items/{si_id}/capabilities", headers=TESTER).json()["capabilities"]
        assert caps == [], si_id
        body = client.get(f"/api/scope-items/{si_id}/offerings", headers=TESTER).json()
        assert body["catalogue_alignment"]["catalogue_reaches"] == [], si_id   # the catalogue reaches nothing for them
        if body["decision"]["link_status"] == "PRODUCTISED":
            # Agentic Workforce is the decision; Readiness & Prerequisites also
            # delivers SPOG's Agentforce-readiness capability, as the workbook says
            assert body["offerings"][0]["offering_id"] == "OFF-AGW" and body["offerings"][0]["is_primary"], si_id
        else:
            assert body["offerings"] == [], si_id
    on_rail = conn.execute(
        "SELECT count(*) AS n FROM mapping.filter_by_capability(1, NULL, NULL) f "
        "JOIN mapping.scope_item_classification k ON k.si_id = f.si_id"
    ).fetchone()["n"]
    assert on_rail == 0


def test_the_catalogue_card_names_the_classification_not_an_approved_link(client, approved):
    item = client.get("/api/scope-items/SI-AGF-009", headers=TESTER).json()
    assert item["linkage_status"] == "DELIVERY_SERVICE"
    assert item["sub_cap_ids"] is None
    # the reviewed decision, not the catalogue (0016); in v5.2 Deployment is a
    # delivery service on both rails — one language — so it is in no offering
    assert item["offering_ids"] is None and item["offering_link_status"] == "DELIVERY_SERVICE" and item["service_type"] == "DEPLOYMENT"
    # and a productised classified item still carries its offering (Feature Enablement, AGW)
    assert client.get("/api/scope-items/SI-AGF-012", headers=TESTER).json()["offering_ids"] == ["OFF-AGW"]


def test_a_no_capability_link_recorded_by_a_reviewer_governs_like_a_service_activity(client, conn, approved):
    """The seed's rows say SERVICE_ACTIVITY (0007). A NO_CAPABILITY_LINK a
    reviewer records later must keep the item off both rails just the same —
    which is what 0009 makes true in the views, for a row of either kind."""
    conn.execute(
        "UPDATE mapping.scope_item_classification SET classification = 'NO_CAPABILITY_LINK' "
        "WHERE si_id = 'SI-AGF-009' AND domain = 'CAPABILITY'"
    )
    item = client.get("/api/scope-items/SI-AGF-009", headers=TESTER).json()
    assert item["linkage_status"] == "NO_CAPABILITY_LINK"
    assert item["sub_cap_ids"] is None
    caps = client.get("/api/scope-items/SI-AGF-009/capabilities", headers=TESTER).json()["capabilities"]
    body = client.get("/api/scope-items/SI-AGF-009/offerings", headers=TESTER).json()
    assert caps == [] and body["catalogue_alignment"]["catalogue_reaches"] == []
    assert body["offerings"] == [] and body["decision"]["link_status"] == "DELIVERY_SERVICE"   # the reviewed decision stands (0016, 0019)
    assert body["decision"]["label"] == "Delivery service · Deployment"


def test_the_widest_item_is_no_longer_a_classified_one(conn, approved):
    """Before 0007 five classified Agentforce items carried 9 sub-capabilities
    each — everything their Group had — and were the widest in the master. With
    the narrowing rows approved as well (section C2), nothing carries more than
    three, and none of the fifteen carries anything."""
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'APPROVED'")
    widest = conn.execute(
        "SELECT si_id, count(DISTINCT sub_cap_id) AS n FROM mapping.v_scope_item_capability "
        "GROUP BY si_id ORDER BY n DESC, si_id LIMIT 1"
    ).fetchone()
    assert widest["n"] <= 3 and widest["si_id"] not in FIFTEEN


# ---- F-17: the disagreement is a Data Quality count ---------------------------

def test_data_quality_counts_where_a_classification_overrides_a_bridge(client, steward, approved):
    dq = client.get("/api/data-quality", headers=steward).json()["v_classification_overrides_bridge"]
    assert dq["count"] == 15
    assert {r["si_id"] for r in dq["rows"]} == set(FIFTEEN)
    row = next(r for r in dq["rows"] if r["si_id"] == "SI-AGF-009")
    assert row["classification"] == "SERVICE_ACTIVITY" and len(row["would_resolve_to"]) == 9


def test_maintenance_reports_what_the_bridge_would_give_a_classified_item(client, steward, approved):
    m = client.get("/api/admin/scope-items/SI-AGF-009/mapping", headers=steward).json()["mapping"]
    assert m["sub_cap_ids"] == []                       # the classification wins
    assert m["contradiction"] is True
    assert len(m["would_resolve_to"]) == 9              # and the screen can say what it is winning over


def test_narrowing_onto_the_whole_group_is_named_as_such(client, conn, steward, approved):
    """120 items' narrowing rows equal their Group's bridge: mapped by hand, onto
    everything. The maintenance list says so rather than implying a subset."""
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'APPROVED'")
    whole = conn.execute(
        """
        SELECT s.si_id FROM gsim.scope_item s
          JOIN mapping.group_l4_link g ON g.platform_name = s.platform_name AND g.group_name = s.group_name
          LEFT JOIN mapping.scope_item_feature_link f ON f.si_id = s.si_id AND f.l4_key = g.l4_key
         GROUP BY s.si_id HAVING count(g.l4_key) = count(f.l4_key) AND count(f.l4_key) > 0
         ORDER BY s.si_id LIMIT 1
        """
    ).fetchone()["si_id"]
    row = next(r for r in client.get(f"/api/admin/scope-items?q={whole}", headers=steward).json()["scope_items"]
               if r["si_id"] == whole)
    assert row["manually_mapped"] is True and row["narrowing_covers_whole_group"] is True


# ---- F-02: rows the seed resolved by pair are marked -------------------------

def test_group_review_marks_rows_resolved_by_pair_and_lists_them_first(client, steward, approved):
    # SI-AGF-007's witnesses on L3-SF-PROMPT-BUILDER were not found by name
    d = client.get("/api/mapping/groups/Agentforce/Agentforce", headers=steward).json()
    pair_rows = [r for r in d["l4_rows"] if r["resolved_by_pair"]]
    assert pair_rows, "the Agentforce Group carries pair-resolved rows"
    assert all(r["l3_id"] == "L3-SF-PROMPT-BUILDER" for r in pair_rows)
    assert "SI-AGF-007" in pair_rows[0]["pair_witnesses"]
    first_exact = next(i for i, r in enumerate(d["l4_rows"]) if not r["resolved_by_pair"])
    assert all(r["resolved_by_pair"] for r in d["l4_rows"][:first_exact])


# ---- F-19: approval and confirmation are both reported -----------------------

def test_group_worklist_says_who_approved_in_bulk_and_that_nobody_confirmed(client, steward, approved):
    body = client.get("/api/mapping/groups", headers=steward).json()
    assert body["approved_not_confirmed"] == 69 and body["awaiting_review"] == 72
    g = next(x for x in body["groups"] if x["group_name"] == "Identity Resolution")
    assert g["approved_by"] == "test" and g["approved_at"] is not None and g["reviewed_at"] is None


# ---- F-05 / F-08: roles come from the database --------------------------------

def test_the_roles_endpoint_is_the_gsim_role_table(client, conn, writer):
    roles = client.get("/api/reference/vocabulary", headers=TESTER).json()["roles"]
    assert roles == [r["role_name"] for r in conn.execute("SELECT role_name FROM gsim.role ORDER BY 1").fetchall()]
    assert "Architect" in roles and "Data Migration Consultant" not in roles


def test_a_custom_line_with_a_role_the_master_does_not_have_is_refused(client, writer):
    _, rev = make_estimate(client)
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "x", "platform": "Data Cloud", "role": "Data Migration Consultant",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_ROLE"
    ok = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "x", "platform": "Data Cloud", "role": "Architect",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
    assert ok.status_code == 201


# ---- F-06, F-13, F-14: the estimate's own hygiene ------------------------------

def test_the_estimate_list_says_when_a_total_is_out_of_date(client, writer):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["scope_hours"] == 48 and row["calculation_stale"] is False
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 4})
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["scope_hours"] == 48 and row["calculation_stale"] is True


def test_deal_assumptions_are_the_deals_not_the_sources(client, conn, writer):
    _, rev = make_estimate(client)
    # one of the 199 items whose source Assumptions is not blank
    si_id = conn.execute("SELECT si_id FROM gsim.scope_item WHERE assumptions IS NOT NULL ORDER BY si_id LIMIT 1").fetchone()["si_id"]
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si_id}).json()
    assert line["deal_assumptions"] is None          # nothing pre-filled
    assert line["snap_assumptions"] is not None      # the source's stay on the snapshot beside it


def test_archiving_twice_is_one_archive(client, writer):
    est, _ = make_estimate(client)
    assert client.post(f"/api/estimates/{est}/archive", headers=TESTER).json()["status"] == "ARCHIVED"
    assert client.post(f"/api/estimates/{est}/archive", headers=TESTER).status_code == 200


# ---- F-09: sign-in reads before it writes -----------------------------------

def test_a_known_account_is_not_rewritten_on_every_request(client, conn, writer):
    conn.execute("UPDATE auth.app_user SET display_name = 'Tester' WHERE user_id = 'tester@zennify.com'")
    before = conn.execute("SELECT xmin FROM auth.app_user WHERE user_id = 'tester@zennify.com'").fetchone()["xmin"]
    for _ in range(3):
        client.get("/api/me", headers=TESTER)
    after = conn.execute("SELECT xmin, display_name FROM auth.app_user WHERE user_id = 'tester@zennify.com'").fetchone()
    assert after["xmin"] == before and after["display_name"] == "Tester"
