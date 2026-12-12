"""Every tool in the catalogue, called once through /mcp with real arguments.

This is the test the placeholder bug needed and did not have. A tool is a
method, a path and a schema; nothing checks that the path is a route this
application serves, or that the schema is the shape that route accepts, except
calling it. So this walks the whole catalogue as an Administrator, in an order
where each write produces what the next call needs, and fails on anything that
says the tool and the route disagree:

  404  the path does not exist, or a placeholder was not substituted
  405  the method is wrong for that path
  422  the arguments are not the shape the route accepts
  5xx  the route crashed

A governed refusal (403, 409, 400 with a rule code) is the application doing
its job and is not a mapping defect — but the walk is arranged so that none
occurs, and every call here is asserted to succeed outright. If a route's
contract changes, this fails with the tool's name and the response.
"""
import os

os.environ.setdefault("ESTIMATOR_SESSION_SECRET", "test-secret-for-signing-only")

from app.mcp.tools import CATALOGUE  # noqa: E402

from conftest import grant  # noqa: E402
from test_mcp import bearer, rpc  # noqa: E402

STEWARD = "steward@zennify.com"


def _call(client, headers, name, **arguments):
    body = rpc(client, headers, "tools/call", {"name": name, "arguments": arguments}).json()
    assert "error" not in body, f"{name}: protocol error {body['error']}"
    result = body["result"]
    assert result.get("isError") is not True, f"{name}{arguments}: {result['content'][0]['text']}"
    return result.get("structuredContent") or {}


def test_every_tool_reaches_its_route_and_succeeds(client, conn):
    grant(conn, STEWARD, "GSIM_STEWARD", "ADMIN")
    headers = bearer(client, email=STEWARD)
    walked: set[str] = set()

    def call(name, **arguments):
        walked.add(name)
        return _call(client, headers, name, **arguments)

    # ---- real identifiers from the seeded catalogue, never hand-typed ----
    si = conn.execute("SELECT si_id FROM gsim.scope_item ORDER BY si_id LIMIT 1").fetchone()["si_id"]
    l1 = conn.execute("SELECT l1_key FROM capref.l1_capability WHERE release_id = 1 ORDER BY 1 LIMIT 1").fetchone()["l1_key"]
    l2 = conn.execute("SELECT sub_cap_id FROM capref.l2_subcapability WHERE release_id = 1 ORDER BY 1 LIMIT 1").fetchone()["sub_cap_id"]
    offering = conn.execute("SELECT offering_id FROM offering.offering WHERE offering_level = 'OFFERING' ORDER BY 1 LIMIT 1").fetchone()["offering_id"]
    # an item whose offering decision is PROPOSED (the whole reference set is, at seed)
    pending = conn.execute(
        "SELECT si_id FROM offering.scope_item_mapping WHERE mapping_status = 'PROPOSED' AND status = 'PRODUCTISED' ORDER BY si_id LIMIT 2").fetchall()
    bridge = conn.execute(
        "SELECT platform_name, l3_id FROM mapping.platform_l3_link WHERE mapping_status = 'PROPOSED' ORDER BY 1, 2 LIMIT 1").fetchone()
    group_row = conn.execute(
        """SELECT g.platform_name, g.group_name, g.l4_key
             FROM mapping.group_l4_link g
             JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
            WHERE l4.l3_id = %s AND g.platform_name = %s AND g.mapping_status = 'PROPOSED'
            ORDER BY 1, 2, 3 LIMIT 1""", (bridge["l3_id"], bridge["platform_name"])).fetchone()
    item_row = conn.execute(
        """SELECT f.si_id, f.l4_key FROM mapping.scope_item_feature_link f
             JOIN gsim.scope_item s ON s.si_id = f.si_id
            WHERE f.l4_key = %s AND s.platform_name = %s AND s.group_name = %s AND f.mapping_status = 'PROPOSED'
            ORDER BY 1 LIMIT 1""", (group_row["l4_key"], group_row["platform_name"], group_row["group_name"])).fetchone()
    classified = conn.execute(
        "SELECT si_id FROM mapping.scope_item_classification WHERE domain = 'CAPABILITY' AND mapping_status = 'PROPOSED' ORDER BY 1 LIMIT 1").fetchone()["si_id"]

    # ---- reading ----
    me = call("whoami")
    assert me["email"] == STEWARD
    assert "release_id" in call("current_release")
    assert len(call("vocabulary")["roles"]) == 6
    legal = call("legal_binding_set", platform=group_row["platform_name"], group=group_row["group_name"])
    assert legal["platform_name"] == group_row["platform_name"] and legal["sub_capabilities"]
    call("list_platforms")
    call("list_capabilities")
    call("list_sub_capabilities", l1_key=l1)
    call("scope_items_for_sub_capability", sub_cap_id=l2)
    call("list_offerings")
    call("offering_capabilities", offering_id=offering)
    call("scope_items_for_offering", offering_id=offering)
    dps = call("list_data_product_offerings", offering_id="OFF-DMOD")
    assert dps["count"] == 21
    call("scope_items_for_offering", offering_id="OFF-DMOD", data_product="OFF-DMOD-D01")
    preview = call("preview_offering_link", platform="Data Cloud", group="Identity Resolution",
                   template_name="Walked preview", description="household identity resolution across cores")
    assert preview["routed_offering_id"] == "OFF-DMOD"
    assert call("search_scope_items", q="data", limit=5)["items"]
    assert call("search_scope_items", platform=bridge["platform_name"], limit=5)["items"]
    assert call("get_scope_item", si_id=si)["si_id"] == si
    call("scope_item_capabilities", si_id=si)
    call("scope_item_offerings", si_id=si)
    call("data_quality", limit=5)
    call("audit_log", limit=5, actor=STEWARD)
    call("audit_log", limit=5, action="LOGIN", entity="auth.app_user", entity_id=STEWARD,
         date_from="2000-01-01T00:00:00Z", date_to="2999-01-01T00:00:00Z", offset=0)

    # ---- the review surface, read ----
    call("review_queue")
    call("list_platform_links", status="PROPOSED", limit=10, offset=0)
    call("list_group_links", platform=group_row["platform_name"], group=group_row["group_name"], limit=10, offset=0)
    call("list_item_links", si_id=item_row["si_id"], status="PROPOSED", limit=10, offset=0)
    call("list_groups_for_review", reviewed=False)
    call("get_group_review", platform_name=group_row["platform_name"], group_name=group_row["group_name"])
    call("offering_review_items", si_id=si)
    assert call("offering_review_items", state="PROPOSED", limit=5)["total"] >= 1
    # the v5.2 queues (0019): membership, the rulings, the auto-approved queue, the registry
    membership = call("offering_membership", si_id="SI-DC-050")
    assert "builds" in membership and "enables" in membership
    assert call("offering_trace", si_id="SI-DC-027")["links"] >= 1
    assert call("delivery_service_disagreement")["count"] == 16
    # the two rails side by side and the gap register (PLAN.md §35): every published item has a verdict;
    # the register names the six clusters and the thirteen catalogue offerings
    tr = call("offering_traceability")
    assert sum(v["items"] for v in tr["verdicts"]) == tr["published"] >= 387
    assert call("offering_traceability", verdict="NOT_APPLICABLE", limit=5)["total"] >= 100
    gp = call("offering_gaps")
    assert len(gp["gaps"]) == 6 and gp["totals"]["catalogue_offerings"] == 13 and gp["totals"]["catalogue_offerings_uncontracted"] == 5
    # the catalogue aligned to the offerings (PLAN.md §38): the evaluation per item, the dry run, the write
    al = call("catalogue_alignment", si_id="SI-DC-027")
    assert al["total"] == 1 and "offerings_of_record" in al["items"][0] and "accuracy" in al["items"][0] and "accuracy_pct" in al["totals"]
    dry = call("align_catalogue_to_offerings", dry_run=True)
    assert dry["dry_run"] and isinstance(dry["written"], list)
    done = call("align_catalogue_to_offerings", note="QA walk")
    assert len(done["written"]) == len(dry["written"]) and done["totals"]["unreached"] == 0
    rulings = call("list_offering_rulings")
    assert rulings["pending_rulings"] == 4 and rulings["pending_rows"] == 35
    ruled = call("apply_offering_ruling", ruling_id="R1-INTEGRATION", decision="KEEP", note="QA walk: GTM wording stands")
    assert ruled["rows"] == 8 and ruled["changed"] == []
    conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'APPROVED', origin = 'AUTOLINK', method = 'AUTO_LINK', reviewed_by = 'autolink', reviewed_at = now() WHERE si_id = 'SI-DC-037'")
    assert call("revert_auto_link", si_id="SI-DC-037", note="QA walk: a person does not stand behind it")["mapping_status"] == "PROPOSED"
    conn.execute("INSERT INTO gsim.platform (platform_name, platform_abbr) VALUES ('Tableau', 'TBL') ON CONFLICT DO NOTHING")
    alias = call("register_platform_alias", gsim_platform="Tableau", platform_id="PLT-TBL", note="QA walk")
    assert "OFF-DLP" in alias["offerings_now_valid"]

    # ---- estimating, in the order the objects come into existence ----
    est = call("create_estimate", estimate_name="Catalogue walk", client_name="QA")
    estimate_id, revision_id = est["estimate_id"], est["revisions"][0]["revision_id"]
    call("get_estimate", estimate_id=estimate_id)
    # version 2 (handoff_v2/docs/13 §11): the size is derived by the calculation and is not a setting
    call("set_revision_settings", revision_id=revision_id, overall_complexity="Medium",
         risk_level="Low", new_logo=False, delivery_location="Onshore")
    settings = call("get_revision", revision_id=revision_id)
    assert settings["overall_complexity"] == "Medium" and settings["delivery_location"] == "Onshore"
    line = call("add_line", revision_id=revision_id, si_id=si, selected_complexity=2, quantity=1,
                deal_assumptions="walked", story_name="first story")
    line_id = line["line_id"]
    # listed only now: an estimate with no line on any revision is deliberately
    # left off the list, so this is the first point at which it can appear
    assert any(e["estimate_id"] == estimate_id for e in call("list_estimates")["estimates"])
    call("update_line", line_id=line_id, quantity=2, story_name="walked",
         selected_complexity=3, deal_assumptions="walked assumptions")
    stored = call("get_revision", revision_id=revision_id)["lines"][0]
    assert float(stored["quantity"]) == 2 and stored["story_name"] == "walked"
    assert stored["selected_complexity"] == 3 and stored["deal_assumptions"] == "walked assumptions"
    call("validate_revision", revision_id=revision_id)
    # the four deal settings are chosen at Calculate (PLAN §52.5, gate G5): the first calculation carries them
    call("calculate_revision", revision_id=revision_id, complexity="Medium", risk="Medium", new_logo=False, location="Onshore")
    rev = call("get_revision", revision_id=revision_id)
    assert any(l["line_id"] == line_id for l in rev["lines"])
    assert rev["full_estimate"] is not None and rev["full_estimate"]["rule_version"] == "v2.0.0"
    # Try changes (API-016): the same lines under other deal settings, nothing written
    # several line changes in one call (PLAN.md §65): a line added and removed again, so what follows is unchanged
    batch = call("edit_lines", revision_id=revision_id, add=[{"si_id": si, "quantity": 2}])
    assert call("edit_lines", revision_id=revision_id, remove=[batch["added"][0]["line_id"]])["lines"] == batch["lines"] - 1
    # the estimate in words, by topic, and the same revision in summary (PLAN.md §62)
    topics = call("explain_revision", revision_id=revision_id)["topics"]
    assert topics and call("explain_revision", revision_id=revision_id, topics=[topics[0]["key"]])["explanation"][0]["text"]
    assert call("get_revision", revision_id=revision_id, detail="summary")["lines"]["rows"]
    tried = call("try_revision_settings", revision_id=revision_id, complexity="High", risk="High", new_logo=True, location="Offshore")
    assert tried["tried"]["settings"]["risk"] == "High" and "delta" in tried
    # …or only the setting to vary: the others are the revision's own
    one = call("try_revision_settings", revision_id=revision_id, risk="High")
    assert one["tried"]["settings"] == {**one["current"]["settings"], "risk": "High"}
    # the override rule, exercised the way a person would: hours AND a reason
    call("update_line", line_id=line_id, adjusted_hours=12.5, adjustment_reason="QA walk override")
    overridden = call("get_revision", revision_id=revision_id)["lines"][0]
    assert float(overridden["adjusted_hours"]) == 12.5
    assert overridden["adjustment_reason"] == "QA walk override"   # stored WITH its reason
    call("update_line", line_id=line_id, clear_override=True)
    assert call("get_revision", revision_id=revision_id)["lines"][0]["adjusted_hours"] is None
    call("remove_line", line_id=line_id)
    # Clear all (API-016): a line added, then every line removed at once with the confirmation
    call("add_line", revision_id=revision_id, si_id=si, selected_complexity=2, quantity=1)
    assert call("clear_revision_lines", revision_id=revision_id, confirm=True)["removed"] == 1
    # a custom line (scope the library does not have) is estimated, staffed and priced like any other
    custom = call("add_custom_line", revision_id=revision_id, template_name="Walked custom scope", platform="MuleSoft",
                  role="Developer", level_1_hours=8, level_2_hours=16, level_3_hours=24, estimating_factor="Fixed Estimate")
    call("set_revision_settings", revision_id=revision_id, overall_complexity="Medium", risk_level="Medium", new_logo=False, delivery_location="Onshore")
    fe = call("calculate_revision", revision_id=revision_id)["full_estimate"]
    traced = next(l for l in fe["lines"] if l["line_id"] == custom["line_id"])
    assert float(traced["scope_hours"]) == 16 and float(traced["staffed_hours"]) > 0 and float(fe["totals"]["revenue_with_contingency"]) > 0
    # the staffing plan adjusted by hand (PLAN §52.6): one week of a row the rules produced, then back to the rules
    plan = call("list_staffing_adjustments", revision_id=revision_id)
    assert plan["adjustments"] == [] and plan["rows"]
    row = plan["rows"][0]
    was = float(row["rule_weekly_hours"][0])
    after = call("set_staffing_adjustment", revision_id=revision_id, row_key=row["row_key"], hours=was + 4, scope="week", week_no=1)
    assert float(after["full_estimate"]["totals"]["staffed_hours"]) == float(fe["totals"]["staffed_hours"]) + 4
    listed = call("list_staffing_adjustments", revision_id=revision_id)["adjustments"]
    assert [(a["row_key"], a["week_no"], float(a["hours"]), float(a["rule_hours"])) for a in listed] == [(row["row_key"], 1, was + 4, was)]
    cleared = call("clear_staffing_adjustments", revision_id=revision_id, row_key=row["row_key"])
    assert cleared["cleared"] == 1 and float(cleared["full_estimate"]["totals"]["staffed_hours"]) == float(fe["totals"]["staffed_hours"])
    # the timeline adjusted by hand (PLAN §72): one week more on the last phase, read, then back to the calculated timeline
    weeks = fe["derived"]["total_weeks"]
    longer = call("set_timeline_adjustment", revision_id=revision_id, phase="post", delta_weeks=1, reason="walk")
    assert longer["full_estimate"]["derived"]["total_weeks"] == weeks + 1 and longer["timeline_adjustments"][0]["reason"] == "walk"
    assert call("list_timeline_adjustments", revision_id=revision_id)["totals"]["calculated_total_weeks"] == weeks
    back = call("clear_timeline_adjustments", revision_id=revision_id)
    assert back["cleared"] == 1 and back["full_estimate"]["totals"] == cleared["full_estimate"]["totals"]
    # the tick is saved and changes no figure
    assert call("set_include_contingency", revision_id=revision_id, include_contingency=True)["include_contingency"] is True
    assert call("get_revision", revision_id=revision_id)["include_contingency"] is True
    call("remove_line", line_id=custom["line_id"])
    call("create_revision", estimate_id=estimate_id)

    # ---- the review decisions, in the order the triggers require ----
    call("decide_platform_link", platform_name=bridge["platform_name"], l3_id=bridge["l3_id"], decision="APPROVE")
    call("decide_group_link", platform_name=group_row["platform_name"], group_name=group_row["group_name"],
         l4_key=group_row["l4_key"], decision="APPROVE")
    call("decide_item_link", si_id=item_row["si_id"], l4_key=item_row["l4_key"], decision="APPROVE")
    call("decide_capability_classification", si_id=classified, decision="APPROVE")

    # The offering decisions (migration 0016): one approved, one rejected, the
    # Low-confidence band approved in bulk, and an automatic row confirmed.
    decided = call("decide_offering_link", si_id=pending[0]["si_id"], decision="APPROVE", comment="QA walk")
    assert decided["mapping_status"] == "APPROVED"
    call("decide_offering_link", si_id=pending[1]["si_id"], decision="REJECT")
    assert call("bulk_approve_offering_links", confidence=["L"])["approved"] >= 1
    # the reviewer's own decision through the connector: Platform Governance / CoE Recommendations becomes a
    # delivery service with no offering (PLAN.md §36), and the card then says so only when the capability side agrees
    replaced = call("replace_offering_decision", si_id="SI-CHM-003", link_status="DELIVERY_SERVICE", service_type="CHANGE_MANAGEMENT",
                    reason="QA walk: recommendations leave no built component")
    assert replaced["link_status"] == "DELIVERY_SERVICE" and replaced["offering_id"] is None and replaced["service_type"] == "CHANGE_MANAGEMENT"
    conn.execute("UPDATE offering.scope_item_mapping SET reviewed_by = 'autolink' WHERE si_id = %s", (pending[0]["si_id"],))
    assert call("confirm_offering_link", si_id=pending[0]["si_id"])["reviewed_by"] == STEWARD

    # ---- the library (PLAN.md §19.4): propose, import, review, publish, map, classify, retire ----
    call("console_overview")
    call("data_quality_view", view="v_blank_estimating_factor", limit=5)
    proposed = call("propose_scope_item", platform_name="Data Cloud", group_name="Identity Resolution",
                    template_name="Walked candidate", description="proposed through the connector",
                    role_name="Consultant", level_1_hours=1, level_2_hours=2, level_3_hours=3,
                    assumptions="walked assumptions", estimating_factor="Fixed Estimate",
                    scoping_guidance="walked guidance", scoping_questions="walked questions",
                    designation="PLATFORM_BUILD", sub_cap_ids=[])
    candidate_id = proposed["candidate_id"]
    imported = call("import_scope_items", rows=[
        {"Platform": "Data Cloud", "Group": "Identity Resolution", "Scope Item": "Walked import",
         "Description": "imported through the connector", "Role": "Consultant", "Low": 1, "Medium": 2, "High": 3}],
        commit=True, file_name="walk.json", designation_default="PLATFORM_BUILD")
    assert imported["candidates_created"] == 1
    assert call("list_candidates", status="SUBMITTED", limit=5)["total"] >= 2
    call("review_candidate", candidate_id=candidate_id, decision="APPROVE", comment="walked")
    published = call("publish_candidate", candidate_id=candidate_id)
    new_si = published["si_id"]
    call("get_scope_item_admin", si_id=new_si)
    call("set_scope_item_mapping", si_id=new_si, sub_cap_ids=[], reason="QA walk: inherit the Group")
    call("set_scope_item_classification", si_id=new_si, classification="SERVICE_ACTIVITY", reason="QA walk")
    # the classification is a proposal, so it waits — it does not take effect here
    assert conn.execute(
        "SELECT mapping_status::text AS s FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'CAPABILITY'",
        (new_si,)).fetchone()["s"] == "PROPOSED"
    call("set_scope_item_lifecycle", si_id=new_si, status="RETIRED", reason="QA walk")
    assert conn.execute("SELECT lifecycle_status FROM gsim.scope_item WHERE si_id = %s",
                        (new_si,)).fetchone()["lifecycle_status"] == "RETIRED"
    # every row the connector wrote says so in the ledger
    channels = {r["c"] for r in conn.execute(
        "SELECT detail->>'channel' AS c FROM audit.audit_event WHERE actor = %s AND entity = 'govern.scope_item_candidate'",
        (STEWARD,)).fetchall()}
    assert channels == {"connector"}

    # ---- the custom-scope scout (0017): what it watches, and the one decision a person makes ----
    assert "counts" in call("scout_clusters", status="WATCHING", limit=5)
    dismissed = conn.execute(
        """INSERT INTO govern.scout_cluster (fingerprint, platform_name, group_name_norm, template_name_norm, status, decided_by, decided_at)
           VALUES ('walk', 'Data Cloud', 'walk', 'walk', 'DISMISSED', 'walk', now()) RETURNING cluster_id""").fetchone()["cluster_id"]
    assert call("reopen_scout_cluster", cluster_id=str(dismissed), note="QA walk")["status"] == "WATCHING"

    # ---- the artifact prototype's store (PLAN.md §55): a document goes in whole, comes back whole, and goes ----
    body = {"id": "walk", "name": "QA walk", "lines": []}
    assert call("save_prototype_estimate", doc_id="walk", body=body)["doc_id"] == "walk"
    assert [d["body"] for d in call("list_prototype_estimates")["estimates"]] == [body]
    assert call("delete_prototype_estimate", doc_id="walk")["deleted"] is True
    assert call("list_prototype_estimates")["estimates"] == []

    # ---- and every one of them was walked ----
    missing = sorted(t.name for t in CATALOGUE if t.name not in walked)
    assert not missing, f"tools in the catalogue this walk never called: {missing}"
