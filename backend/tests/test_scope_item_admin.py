"""Scope Item Maintenance — mapping an existing item by hand, and removing one.

Two rules run through all of it. A mapping is never wider than the item's own
Group, and the database enforces that whatever the API asks for. A removal is
either retirement, which keeps the row so everything pointing at it still
resolves, or a permanent deletion, which takes the row and releases what named
it. Whatever put an item there — the workbook or an Administrator through the
candidate flow — it removes the same way; only an estimate line still refuses,
because the schema requires a library line to name its Scope Item.
"""
import pytest

from conftest import TESTER, grant, make_estimate

MAINT = "/api/admin/scope-items"


def _bridged_item(conn, min_subs=2):
    """A published item whose Group bridges to at least `min_subs`
    sub-capabilities — the only kind narrowing can say anything about."""
    row = conn.execute(
        """
        SELECT s.si_id, s.platform_name, s.group_name,
               count(DISTINCT l4.sub_cap_id) AS subs
          FROM gsim.scope_item s
          JOIN mapping.group_l4_link g
            ON g.platform_name = s.platform_name AND g.group_name = s.group_name
          JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
         WHERE s.lifecycle_status = 'PUBLISHED'
         GROUP BY s.si_id, s.platform_name, s.group_name
        HAVING count(DISTINCT l4.sub_cap_id) >= %s
         ORDER BY count(DISTINCT l4.sub_cap_id), s.si_id
         LIMIT 1
        """,
        (min_subs,),
    ).fetchone()
    assert row, "the seeded data should carry a Group bridged onto several sub-capabilities"
    return row


def _deletable(conn):
    """An item nothing points at — which, on a freshly seeded database before
    anyone has estimated, is any of them."""
    row = conn.execute(
        """
        SELECT s.si_id FROM gsim.scope_item s
         WHERE s.lifecycle_status = 'PUBLISHED'
           AND NOT EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.si_id = s.si_id)
           AND NOT EXISTS (SELECT 1 FROM estimate.import_row i WHERE i.matched_si_id = s.si_id)
           AND NOT EXISTS (SELECT 1 FROM govern.publication_event p WHERE p.si_id = s.si_id)
           AND NOT EXISTS (SELECT 1 FROM insight.scope_item_usage_stats u WHERE u.si_id = s.si_id)
           AND NOT EXISTS (SELECT 1 FROM insight.pattern_change c WHERE c.si_id = s.si_id)
         ORDER BY s.si_id DESC LIMIT 1
        """
    ).fetchone()
    assert row, "a freshly seeded database should hold an item nothing points at"
    return row["si_id"]


# ---------------- the layer is the Administrator's ----------------

@pytest.mark.parametrize("method,path,body", [
    ("get", MAINT, None),
    ("get", f"{MAINT}/deletions", None),
    ("get", f"{MAINT}/SI-DC-037", None),
    ("get", f"{MAINT}/SI-DC-037/mapping", None),
    ("put", f"{MAINT}/SI-DC-037/mapping", {"sub_cap_ids": [], "reason": "x"}),
    ("post", f"{MAINT}/SI-DC-037/mapping/group-bridge", {"sub_cap_ids": ["P4C1.4.2"], "reason": "x"}),
    ("put", f"{MAINT}/SI-DC-037/classification", {"classification": None, "reason": "x"}),
    ("post", f"{MAINT}/SI-DC-037/lifecycle", {"status": "RETIRED", "reason": "x"}),
    ("request", f"{MAINT}/SI-DC-037", {"reason": "x", "confirm_si_id": "SI-DC-037"}),
])
def test_every_maintenance_endpoint_is_closed_to_an_estimator(client, writer, method, path, body):
    if method == "request":
        r = client.request("DELETE", path, headers=TESTER, json=body)
    else:
        r = getattr(client, method)(path, headers=TESTER, **({"json": body} if body is not None else {}))
    assert r.status_code == 403, f"{method.upper()} {path} was open to an Estimator"
    assert r.json()["detail"]["code"] == "FORBIDDEN"


def test_a_gsim_steward_who_is_not_an_administrator_opens_nothing_here(client, steward_only):
    assert client.get(MAINT, headers=steward_only).status_code == 403


# ---------------- finding an item ----------------

def test_search_reads_every_lifecycle_state_because_a_retired_item_must_be_findable(client, conn, steward):
    conn.execute("UPDATE gsim.scope_item SET lifecycle_status = 'RETIRED' WHERE si_id = 'SI-DC-037'")
    published = client.get(f"{MAINT}?lifecycle=PUBLISHED&q=SI-DC-037", headers=steward).json()
    assert published["total"] == 0
    retired = client.get(f"{MAINT}?lifecycle=RETIRED&q=SI-DC-037", headers=steward).json()
    assert [s["si_id"] for s in retired["scope_items"]] == ["SI-DC-037"]
    # and the catalogue, which reads PUBLISHED only, no longer has it
    assert client.get("/api/scope-items/SI-DC-037", headers=TESTER).status_code == 404


def test_search_matches_identifier_template_and_description(client, steward):
    by_id = client.get(f"{MAINT}?q=SI-DC-037", headers=steward).json()
    assert [s["si_id"] for s in by_id["scope_items"]] == ["SI-DC-037"]
    name = by_id["scope_items"][0]["template_name"]
    by_name = client.get(f"{MAINT}?q={name[:12]}", headers=steward).json()
    assert any(s["si_id"] == "SI-DC-037" for s in by_name["scope_items"])


def test_the_detail_carries_the_fields_the_mapping_and_what_points_at_it(client, steward, approved):
    d = client.get(f"{MAINT}/SI-DC-037", headers=steward).json()
    assert d["scope_item"]["si_id"] == "SI-DC-037"
    assert d["scope_item"]["level_1_hours"] is not None
    assert d["mapping"]["sub_cap_ids"] == ["P4C1.4.2"]
    assert d["dependants"]["estimate_lines"] == 0
    assert d["can_delete"] is True


def test_an_unknown_identifier_is_named_not_guessed_at(client, steward):
    r = client.get(f"{MAINT}/SI-XX-999", headers=steward)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "SCOPE_ITEM_NOT_FOUND"


# ---------------- retirement ----------------

def test_retiring_takes_an_item_out_of_the_catalogue_and_restoring_puts_it_back(client, steward, approved):
    assert client.get("/api/scope-items/SI-DC-037", headers=TESTER).status_code == 200

    r = client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward,
                    json={"status": "RETIRED", "reason": "superseded by the Data Cloud rework"})
    assert r.status_code == 200 and r.json()["lifecycle_status"] == "RETIRED"
    assert client.get("/api/scope-items/SI-DC-037", headers=TESTER).status_code == 404
    assert client.get("/api/scope-items/SI-DC-037/capabilities", headers=TESTER).json()["capabilities"] == []

    back = client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward,
                       json={"status": "PUBLISHED", "reason": "the rework was cancelled"})
    assert back.status_code == 200
    assert client.get("/api/scope-items/SI-DC-037", headers=TESTER).status_code == 200


def test_retiring_keeps_the_row_so_an_estimate_that_used_it_still_resolves(client, conn, writer, steward, approved):
    estimate_id, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 2})
    client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward, json={"status": "RETIRED", "reason": "withdrawn"})
    lines = client.get(f"/api/revisions/{revision_id}", headers=TESTER).json()["lines"]
    assert lines[0]["si_id"] == "SI-DC-037"
    assert lines[0]["snap_template_name"]          # the snapshot was never going to be re-read anyway
    assert conn.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = 'SI-DC-037'").fetchone()


def test_retiring_what_is_already_retired_is_refused_rather_than_silently_repeated(client, steward):
    client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward, json={"status": "RETIRED", "reason": "withdrawn"})
    again = client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward,
                        json={"status": "RETIRED", "reason": "withdrawn"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "LIFECYCLE_UNCHANGED"


def test_a_removal_without_a_reason_is_rejected(client, steward):
    r = client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward, json={"status": "RETIRED", "reason": ""})
    assert r.status_code == 422


def test_retirement_is_audited_with_the_reason(client, conn, steward):
    client.post(f"{MAINT}/SI-DC-037/lifecycle", headers=steward,
                json={"status": "RETIRED", "reason": "duplicated by SI-DC-021"})
    row = conn.execute(
        "SELECT actor, detail FROM audit.audit_event WHERE action = 'RETIRE_SCOPE_ITEM' AND entity_id = 'SI-DC-037'"
    ).fetchone()
    assert row["actor"] == "steward@zennify.com"
    assert row["detail"]["reason"] == "duplicated by SI-DC-021"


# ---------------- permanent deletion ----------------

def test_deletion_is_refused_while_a_library_line_points_at_the_item(client, writer, steward, approved):
    """The one refusal left, and the schema of record is what imposes it:
    CONSTRAINT line_gsim_needs_si requires a library line to name its item."""
    _, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 1})
    r = client.request("DELETE", f"{MAINT}/SI-DC-037", headers=steward,
                       json={"reason": "wrong item", "confirm_si_id": "SI-DC-037"})
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "SCOPE_ITEM_IN_USE"
    assert any(b["kind"] == "estimate_lines_from_library" and b["count"] == 1 for b in detail["blocking"])
    assert "Retire it instead" in detail["rule"]


def test_deletion_needs_the_identifier_typed_back(client, conn, steward):
    si_id = _deletable(conn)
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "never belonged in the master", "confirm_si_id": "SI-XX-000"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CONFIRMATION_DOES_NOT_MATCH"
    assert conn.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()


def test_deleting_takes_the_row_and_its_mapping_and_records_what_went(client, conn, steward, approved):
    si_id = _deletable(conn)
    conn.execute(
        """
        INSERT INTO mapping.scope_item_classification
          (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
        VALUES (%s, 'CAPABILITY', 'NO_CAPABILITY_LINK', 'test', 'PROPOSED', 'USER', 'test')
        ON CONFLICT (si_id, domain) DO NOTHING
        """,
        (si_id,),
    )
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "duplicated by another Platform's item", "confirm_si_id": si_id})
    assert r.status_code == 200 and r.json()["deleted"] is True

    assert conn.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone() is None
    assert conn.execute("SELECT 1 FROM mapping.scope_item_classification WHERE si_id = %s", (si_id,)).fetchone() is None
    assert conn.execute("SELECT 1 FROM mapping.scope_item_feature_link WHERE si_id = %s", (si_id,)).fetchone() is None

    record = conn.execute(
        "SELECT * FROM govern.scope_item_deletion WHERE si_id = %s", (si_id,)
    ).fetchone()
    assert record["reason"] == "duplicated by another Platform's item"
    assert record["deleted_by"] == "steward@zennify.com"
    assert record["template_name"] and record["level_1_hours"] is not None
    assert record["removed_linkage"]["counts"]["classifications"] == 1
    # and it is readable back through the API that recorded it
    listed = client.get(f"{MAINT}/deletions", headers=steward).json()["deletions"]
    assert any(d["si_id"] == si_id and d["reason"] == record["reason"] for d in listed)


def test_a_deleted_item_leaves_the_catalogue_and_the_counts_agree(client, conn, steward, approved):
    si_id = _deletable(conn)
    before = client.get("/api/scope-items?limit=1", headers=TESTER).json()["total"]
    client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                   json={"reason": "never belonged in the master", "confirm_si_id": si_id})
    after = client.get("/api/scope-items?limit=1", headers=TESTER).json()["total"]
    assert after == before - 1
    assert client.get(f"/api/scope-items/{si_id}", headers=TESTER).status_code == 404


def test_deletion_is_audited_with_what_it_removed(client, conn, steward, approved):
    si_id = _deletable(conn)
    client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                   json={"reason": "wrong platform entirely", "confirm_si_id": si_id})
    row = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'DELETE_SCOPE_ITEM' AND entity_id = %s", (si_id,)
    ).fetchone()
    assert row["detail"]["reason"] == "wrong platform entirely"
    assert "removed" in row["detail"]


def test_derived_figures_do_not_make_an_item_undeletable(client, conn, steward, approved):
    """The nightly job's output is not history. Before this, one run of the job
    made every retired item and every item whose estimate had been deleted
    permanently undeletable, with a refusal that named the job as if it were
    a person who had decided something."""
    si_id = _deletable(conn)
    # the rows the nightly job writes, written as the job writes them: the
    # sync role holds INSERT on these tables, the application role does not
    conn.execute("SET ROLE estimator_sync")
    conn.execute(
        """INSERT INTO insight.scope_item_usage_stats
             (si_id, computed_at, window_days, estimates_using, distinct_owners, tier_1_share, tier_2_share,
              tier_3_share, quantity_p50, quantity_p90, override_rate, override_ratio_p50, hours_drift_flag)
           VALUES (%s, now(), 90, 0, 0, 0, 0, 0, 0, 0, 0, NULL, false)""", (si_id,))
    conn.execute(
        """INSERT INTO insight.scope_item_cooccurrence (si_id_a, si_id_b, window_days, computed_at, revisions_together, lift)
           VALUES (LEAST(%s, 'SI-ZZ-999'), GREATEST(%s, 'SI-ZZ-999'), 90, now(), 1, 1.0)""", (si_id, si_id))
    conn.execute(
        "INSERT INTO insight.pattern_change (si_id, change_type, evidence) VALUES (%s, 'GSIM_ITEM_RETIRED', '{}')",
        (si_id,))
    conn.execute("SET ROLE estimator_app")
    detail = client.get(f"{MAINT}/{si_id}", headers=steward).json()
    assert detail["blocking_deletion"] == [], "derived rows must not block"

    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "never belonged in the master", "confirm_si_id": si_id})
    assert r.status_code == 200, r.text
    removed = r.json()["removed"]["counts"]
    assert removed["usage_stats"] == 1 and removed["cooccurrence_rows"] == 1 and removed["pattern_changes_open"] == 1
    for table, where in (("insight.scope_item_usage_stats", "si_id = %s"),
                         ("insight.pattern_change", "si_id = %s"),
                         ("insight.scope_item_cooccurrence", "si_id_a = %s OR si_id_b = %s")):
        params = (si_id, si_id) if "OR" in where else (si_id,)
        assert conn.execute(f"SELECT 1 FROM {table} WHERE {where}", params).fetchone() is None, table


def test_a_decided_pattern_change_goes_with_the_item_rather_than_holding_it(client, conn, steward, approved):
    """It used to block. A pattern change is an observation ABOUT the item and
    says nothing without it, so it leaves with it."""
    si_id = _deletable(conn)
    conn.execute(
        """INSERT INTO insight.pattern_change (si_id, change_type, evidence, status, reviewed_by, reviewed_at)
           VALUES (%s, 'GSIM_HOURS_CHANGED', '{}', 'REVIEWED', 'steward@zennify.com', now())""", (si_id,))
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "never belonged in the master", "confirm_si_id": si_id})
    assert r.status_code == 200, r.text
    assert not conn.execute("SELECT 1 FROM insight.pattern_change WHERE si_id = %s", (si_id,)).fetchone()


def test_an_item_added_through_the_application_deletes_like_any_other(client, conn, writer, steward, approved):
    """The reported defect, and the reason the rule was rewritten.

    Publishing a candidate writes a publication event and points the candidate
    at the new item. Both were blockers, so every item an Administrator added
    here was undeletable from the instant it existed while the workbook's own
    items deleted freely — the rule read "may be deleted unless created here".
    An item is an item, whatever put it there (product owner, 2026-09-08)."""
    _, rev = make_estimate(client, headers=steward)   # promoting is the builder's (§28)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": "Added Through The Application", "platform": "Data Cloud",
        "group": "Brand New Group", "description": "created here, not from the workbook",
        "role": "Consultant", "level_1_hours": 2, "level_2_hours": 4, "level_3_hours": 6,
    }).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward, json={"decision": "APPROVE"})
    si_id = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()["si_id"]

    detail = client.get(f"{MAINT}/{si_id}", headers=steward).json()
    assert detail["dependants"]["publication_events"] >= 1, "this item was published from a candidate"
    # publishing back-fills si_id onto the custom line that proposed it, and the
    # line stays CUSTOM: that reference releases, it does not hold the item
    assert detail["dependants"]["estimate_lines_custom"] == 1
    assert detail["dependants"]["estimate_lines_from_library"] == 0
    assert detail["can_delete"] is True, "none of that may be what stops it being deleted"

    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "added here by mistake", "confirm_si_id": si_id})
    assert r.status_code == 200, r.text
    assert not conn.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()
    # the publication event cannot outlive the item (si_id is NOT NULL), so what
    # it recorded is carried into the deletion record instead of being lost
    assert not conn.execute("SELECT 1 FROM govern.publication_event WHERE si_id = %s", (si_id,)).fetchone()
    recorded = conn.execute(
        "SELECT removed_linkage FROM govern.scope_item_deletion WHERE si_id = %s", (si_id,)).fetchone()
    assert recorded["removed_linkage"]["published_from"], "the publication provenance is kept"
    # the candidate keeps its own row and stops naming the item
    left = conn.execute(
        "SELECT status, published_si_id FROM govern.scope_item_candidate WHERE candidate_id = %s",
        (candidate["candidate_id"],)).fetchone()
    assert left["published_si_id"] is None and left["status"] == "PUBLISHED"
    # and the estimate that proposed it is untouched: the line keeps its snapshot
    line = conn.execute(
        "SELECT line_kind, si_id, snap_template_name FROM estimate.estimate_line WHERE line_id = %s",
        (custom["line_id"],)).fetchone()
    assert line["si_id"] is None and line["line_kind"] == "CUSTOM"
    assert line["snap_template_name"] == "Added Through The Application"


def test_the_list_no_longer_reports_removability_per_row(client, steward, approved):
    """A Removal column answered "can this be deleted?" for all 388 rows. It
    existed to work around a rule that refused most items for the wrong reason;
    with the rule corrected the answer is the same for nearly every row, and the
    item's own delete control says the rest where it matters."""
    row = client.get(f"{MAINT}?limit=1", headers=steward).json()["scope_items"][0]
    assert "can_delete" not in row and "in_use_because" not in row


def test_the_deletable_filter_is_gone_and_does_not_silently_narrow_the_list(client, steward, approved):
    """An unknown query parameter must not be honoured as a filter — otherwise
    a stale link would quietly return a subset and look like missing data."""
    every = client.get(f"{MAINT}?limit=200", headers=steward).json()
    with_stale = client.get(f"{MAINT}?deletable=false&limit=200", headers=steward).json()
    assert with_stale["total"] == every["total"]


# ---------------- manual mapping ----------------

def test_mapping_read_offers_the_group_bridge_as_the_set_it_may_be_bound_to(client, conn, steward, approved):
    item = _bridged_item(conn)
    body = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()
    assert body["scope_item"]["si_id"] == item["si_id"]
    assert len(body["legal_set"]) == item["subs"]
    assert all(c["group_approved"] for c in body["legal_set"])
    assert body["mapping"]["basis"] == "GROUP_INHERITED"


def _approve_item_links(client, conn, si_id, steward):
    """Do what Capability Mapping Review does: confirm the proposed rows."""
    keys = [r["l4_key"] for r in conn.execute(
        "SELECT l4_key FROM mapping.scope_item_feature_link WHERE si_id = %s AND mapping_status = 'PROPOSED'",
        (si_id,)).fetchall()]
    for key in keys:
        r = client.post(f"/api/mapping/item-links/{si_id}/{key}/decision", headers=steward,
                        json={"decision": "APPROVE"})
        assert r.status_code == 200, r.text
    return keys


def test_mapping_an_item_proposes_the_narrowing_and_changes_nothing_yet(client, conn, steward, approved):
    """The product owner's rule: a binding is never written straight to APPROVED.

    Until a reviewer confirms it, the item goes on resolving to its Group's
    approved bridge — the reviewed baseline — so nothing an Administrator types
    on this screen reaches the capability or offering filters unconfirmed."""
    item = _bridged_item(conn)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    chosen = [legal[0]["sub_cap_id"]]

    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                   json={"sub_cap_ids": chosen, "reason": "this item only does identity resolution"})
    assert r.status_code == 200
    body = r.json()
    assert body["l4_rows_proposed"] >= 1
    assert body["mapping_status"] == "PROPOSED"

    # the rows are the item's own, awaiting review, and carry the reason
    rows = conn.execute(
        "SELECT mapping_status::text AS s, rationale, reviewed_by, reviewed_at, proposed_by "
        "FROM mapping.scope_item_feature_link WHERE si_id = %s", (item["si_id"],),
    ).fetchall()
    assert rows and all(x["s"] == "PROPOSED" for x in rows)
    assert all(x["rationale"] == "this item only does identity resolution" for x in rows)
    assert all(x["proposed_by"] == "steward@zennify.com" for x in rows)
    assert all(x["reviewed_by"] is None and x["reviewed_at"] is None for x in rows)

    # nothing has narrowed yet: the item still resolves to its whole Group
    assert body["mapping"]["basis"] == "GROUP_INHERITED"
    assert len(body["mapping"]["sub_cap_ids"]) == item["subs"]
    trace = client.get(f"/api/scope-items/{item['si_id']}/capabilities", headers=TESTER).json()
    assert len({c["sub_cap_id"] for c in trace["capabilities"]}) == item["subs"]

    # and it appears in the queue a reviewer works from
    queue = client.get(f"/api/mapping/item-links?si_id={item['si_id']}&status=PROPOSED", headers=steward).json()
    assert queue["total"] == len(rows)


def test_a_confirmed_narrowing_is_what_the_application_then_reads(client, conn, steward, approved):
    item = _bridged_item(conn)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    chosen = [legal[0]["sub_cap_id"]]
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
               json={"sub_cap_ids": chosen, "reason": "this item only does identity resolution"})

    _approve_item_links(client, conn, item["si_id"], steward)

    after = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert after["sub_cap_ids"] == chosen
    assert after["basis"] == "ITEM_SUBSET"
    trace = client.get(f"/api/scope-items/{item['si_id']}/capabilities", headers=TESTER).json()
    assert sorted({c["sub_cap_id"] for c in trace["capabilities"]}) == sorted(chosen)


def test_mapping_replaces_rather_than_accumulates(client, conn, steward, approved):
    item = _bridged_item(conn, min_subs=3)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    first = [legal[0]["sub_cap_id"]]
    second = [legal[1]["sub_cap_id"]]
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward, json={"sub_cap_ids": first, "reason": "a"})
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward, json={"sub_cap_ids": second, "reason": "b"})
    # the second proposal is the whole statement: the first one is gone, not added to
    proposed = [r["l4_key"] for r in conn.execute(
        "SELECT l4_key FROM mapping.scope_item_feature_link WHERE si_id = %s", (item["si_id"],)).fetchall()]
    _approve_item_links(client, conn, item["si_id"], steward)
    after = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert after["sub_cap_ids"] == second
    assert len(proposed) == len(set(proposed))


def test_an_empty_mapping_returns_the_item_to_its_group_defaults(client, conn, steward, approved):
    item = _bridged_item(conn)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
               json={"sub_cap_ids": [legal[0]["sub_cap_id"]], "reason": "narrowed"})
    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                   json={"sub_cap_ids": [], "reason": "the narrowing was wrong"})
    assert r.json()["reset_to_group_defaults"] is True
    assert r.json()["mapping"]["basis"] == "GROUP_INHERITED"
    assert len(r.json()["mapping"]["sub_cap_ids"]) == item["subs"]
    assert conn.execute(
        "SELECT 1 FROM mapping.scope_item_feature_link WHERE si_id = %s", (item["si_id"],)
    ).fetchone() is None


def test_a_binding_outside_the_group_is_refused_by_name(client, conn, steward, approved):
    item = _bridged_item(conn)
    outside = conn.execute(
        """
        SELECT l2.sub_cap_id FROM capref.l2_subcapability l2
          JOIN capref.capability_release r ON r.release_id = l2.release_id AND r.is_current
         WHERE l2.sub_cap_id NOT IN (
                 SELECT l4.sub_cap_id FROM mapping.group_l4_link g
                   JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
                  WHERE g.platform_name = %s AND g.group_name = %s)
         ORDER BY l2.sub_cap_id LIMIT 1
        """,
        (item["platform_name"], item["group_name"]),
    ).fetchone()["sub_cap_id"]
    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                   json={"sub_cap_ids": [outside], "reason": "it should do this too"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "BINDING_OUTSIDE_LEGAL_SET"
    assert r.json()["detail"]["outside"] == [outside]


def test_an_item_row_cannot_be_approved_before_its_groups_own_row(client, conn, steward):
    """No `approved` fixture here: the seeded Group bridge is still PROPOSED."""
    item = _bridged_item(conn)
    conn.execute("UPDATE mapping.platform_l3_link SET mapping_status = 'APPROVED'")
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                   json={"sub_cap_ids": [legal[0]["sub_cap_id"]], "reason": "too early"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GROUP_BRIDGE_NOT_APPROVED"


def test_mapping_without_a_reason_is_rejected(client, conn, steward, approved):
    item = _bridged_item(conn)
    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward, json={"sub_cap_ids": [], "reason": "  "})
    assert r.status_code == 422


def test_mapping_is_audited_with_what_it_was_and_what_it_became(client, conn, steward, approved):
    item = _bridged_item(conn)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    chosen = [legal[0]["sub_cap_id"]]
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
               json={"sub_cap_ids": chosen, "reason": "narrowed after review"})
    row = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'PROPOSE_SCOPE_ITEM_MAPPING' AND entity_id = %s",
        (item["si_id"],),
    ).fetchone()
    # what was asked for, and what the item still resolves to while it waits
    assert row["detail"]["proposed_sub_cap_ids"] == chosen
    assert row["detail"]["after_sub_cap_ids"] == row["detail"]["before_sub_cap_ids"]
    assert row["detail"]["reason"] == "narrowed after review"

    _approve_item_links(client, conn, item["si_id"], steward)
    decided = conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'ITEM_LINK_APPROVE'").fetchone()["n"]
    assert decided >= 1
    assert len(row["detail"]["before_sub_cap_ids"]) == item["subs"]
    assert row["detail"]["reason"] == "narrowed after review"


def test_the_offering_decision_does_not_move_when_the_capability_mapping_does(client, conn, steward, approved):
    """Migration 0016: the offering is a reviewed decision of its own, read
    beside the capability mapping and not derived from it. Narrowing the
    capability binding changes the sub-capabilities and leaves the offering
    decision exactly where the reviewer put it."""
    item = _bridged_item(conn, min_subs=3)
    before = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    after = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                       json={"sub_cap_ids": [legal[0]["sub_cap_id"]], "reason": "narrowed"}).json()["mapping"]
    # the narrowing is a proposal until a reviewer approves it; the offering
    # decision is a different question and does not move either way
    assert after["offerings"] == before["offerings"]
    assert after["offering_decision"] == before["offering_decision"]
    assert after["offering_decision"]["label"]


# ---------------- widening the Group ----------------

def test_widening_brings_a_sub_capability_into_the_group_and_says_who_else_it_reaches(client, conn, steward, approved):
    item = _bridged_item(conn)
    candidate = conn.execute(
        """
        SELECT DISTINCT f.sub_cap_id
          FROM capref.l4_feature f
          JOIN mapping.platform_l3_link b
            ON b.release_id = f.release_id AND b.l3_id = f.l3_id
           AND b.platform_name = %s AND b.mapping_status = 'APPROVED'
         WHERE f.sub_cap_id NOT IN (
                 SELECT l4.sub_cap_id FROM mapping.group_l4_link g
                   JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
                  WHERE g.platform_name = %s AND g.group_name = %s)
         ORDER BY f.sub_cap_id LIMIT 1
        """,
        (item["platform_name"], item["platform_name"], item["group_name"]),
    ).fetchone()
    if candidate is None:
        pytest.skip("this Platform's bridge carries nothing the Group does not already have")

    r = client.post(f"{MAINT}/{item['si_id']}/mapping/group-bridge", headers=steward,
                    json={"sub_cap_ids": [candidate["sub_cap_id"]], "reason": "the Group does deliver this"})
    assert r.status_code == 201
    body = r.json()
    assert body["l4_rows_added"] >= 1
    assert body["siblings_inheriting"] >= 0

    # it is now in the legal set, and the item can be bound to it
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    assert any(c["sub_cap_id"] == candidate["sub_cap_id"] for c in legal)
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
               json={"sub_cap_ids": [candidate["sub_cap_id"]], "reason": "it is what this item does"})
    _approve_item_links(client, conn, item["si_id"], steward)
    bound = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward)
    assert bound.json()["mapping"]["sub_cap_ids"] == [candidate["sub_cap_id"]]


def test_a_group_cannot_claim_a_capability_its_platform_does_not_carry(client, conn, steward, approved):
    item = _bridged_item(conn)
    unreachable = conn.execute(
        """
        SELECT l2.sub_cap_id FROM capref.l2_subcapability l2
          JOIN capref.capability_release r ON r.release_id = l2.release_id AND r.is_current
         WHERE NOT EXISTS (
                 SELECT 1 FROM capref.l4_feature f
                   JOIN mapping.platform_l3_link b
                     ON b.release_id = f.release_id AND b.l3_id = f.l3_id
                    AND b.platform_name = %s AND b.mapping_status = 'APPROVED'
                  WHERE f.release_id = l2.release_id AND f.sub_cap_id = l2.sub_cap_id)
         ORDER BY l2.sub_cap_id LIMIT 1
        """,
        (item["platform_name"],),
    ).fetchone()["sub_cap_id"]
    r = client.post(f"{MAINT}/{item['si_id']}/mapping/group-bridge", headers=steward,
                    json={"sub_cap_ids": [unreachable], "reason": "we do this"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "NOT_ON_A_BRIDGED_PLATFORM_L3"
    assert r.json()["detail"]["unreachable"] == [unreachable]


# ---------------- classification ----------------

def test_a_classification_is_proposed_and_changes_nothing_until_it_is_confirmed(client, conn, steward, approved):
    item = _bridged_item(conn)
    before = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert before["sub_cap_ids"]

    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    assert r.status_code == 200
    assert r.json()["mapping_status"] == "PROPOSED"
    row = conn.execute(
        "SELECT mapping_status::text AS s, reviewed_by, reviewed_at FROM mapping.scope_item_classification "
        "WHERE si_id = %s AND domain = 'CAPABILITY'", (item["si_id"],)).fetchone()
    assert row["s"] == "PROPOSED" and row["reviewed_by"] is None and row["reviewed_at"] is None
    # the item goes on resolving exactly as it did
    assert r.json()["mapping"]["sub_cap_ids"] == before["sub_cap_ids"]


def test_a_confirmed_service_activity_reaches_no_capability_and_no_offering(client, conn, steward, approved):
    item = _bridged_item(conn)
    before = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert before["sub_cap_ids"]
    client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
               json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    r = client.post(f"/api/mapping/capability-classifications/{item['si_id']}/decision", headers=steward,
                    json={"decision": "APPROVE"})
    assert r.status_code == 200, r.text

    after = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert after["sub_cap_ids"] == []
    # the offering decision is the reviewed link's, not the capability
    # mapping's (migration 0016): classifying the capability leaves it as it was
    assert after["offerings"] == before["offerings"]


def test_re_proposing_a_classification_never_inherits_the_previous_approval(client, conn, steward, approved):
    """A reviewer approved *that* classification, not the next one."""
    item = _bridged_item(conn)
    client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
               json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    r = client.post(f"/api/mapping/capability-classifications/{item['si_id']}/decision", headers=steward,
                    json={"decision": "APPROVE"})
    assert r.status_code == 200, r.text

    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "SERVICE_ACTIVITY", "reason": "restated"})
    assert r.json()["mapping_status"] == "PROPOSED"
    row = conn.execute(
        "SELECT mapping_status::text AS s, reviewed_by FROM mapping.scope_item_classification "
        "WHERE si_id = %s AND domain = 'CAPABILITY'", (item["si_id"],)).fetchone()
    assert row["s"] == "PROPOSED" and row["reviewed_by"] is None
    # and the item resolves again, because the approved classification is gone
    assert client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]["sub_cap_ids"]


def test_no_capability_link_is_refused_on_an_item_that_still_resolves(client, conn, steward, approved):
    item = _bridged_item(conn)
    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "NO_CAPABILITY_LINK", "reason": "it maps to nothing"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "CLASSIFICATION_CONTRADICTS_MAPPING"


def test_clearing_a_classification_lets_the_item_resolve_again(client, conn, steward, approved):
    item = _bridged_item(conn)
    client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
               json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": None, "reason": "it is a platform build after all"})
    assert r.status_code == 200
    assert len(r.json()["mapping"]["sub_cap_ids"]) == item["subs"]


def test_an_unknown_classification_is_named(client, conn, steward, approved):
    item = _bridged_item(conn)
    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "SOMETHING_ELSE", "reason": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_CLASSIFICATION"


def test_the_estimate_journal_does_not_block_a_delete_and_survives_it(client, conn, writer, steward, approved):
    """The journal used to block: the reasoning was that deleting the item would
    leave an append-only record pointing at nothing. It points at nothing in the
    database's own terms either way — insight.estimate_event.si_id carries no
    foreign key at all — so the record is unharmed by the row going, and goes on
    saying exactly what it said before."""
    _, revision_id = make_estimate(client)
    line = client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER,
                       json={"si_id": "SI-DC-037", "quantity": 1}).json()
    client.delete(f"/api/lines/{line['line_id']}", headers=TESTER)

    detail = client.get(f"{MAINT}/SI-DC-037", headers=steward).json()
    assert detail["dependants"]["estimate_lines"] == 0
    assert detail["dependants"]["estimate_events"] >= 1
    assert detail["can_delete"] is True

    r = client.request("DELETE", f"{MAINT}/SI-DC-037", headers=steward,
                       json={"reason": "wrong item", "confirm_si_id": "SI-DC-037"})
    assert r.status_code == 200, r.text
    kept = conn.execute(
        "SELECT count(*) AS n FROM insight.estimate_event WHERE si_id = %s", ("SI-DC-037",)).fetchone()
    assert kept["n"] >= 1, "the journal still names the item it named"


def test_an_import_match_does_not_block_a_delete_and_keeps_its_own_row(client, conn, steward, approved):
    """An import row records that a worksheet line matched this item. It is a
    record of what happened, so it stays — it just stops naming the item."""
    si_id = _deletable(conn)
    job = conn.execute(
        """INSERT INTO estimate.import_job (file_name, file_checksum, storage_uri, status, created_by)
           VALUES ('worksheet.xlsx', 'sha256:test', 'gs://test/worksheet.xlsx', 'PARSED', 'steward@zennify.com')
           RETURNING import_id""").fetchone()
    conn.execute(
        """INSERT INTO estimate.import_row (import_id, row_no, raw_item, match_method, matched_si_id)
           VALUES (%s, 1, 'a worksheet line', 'PLATFORM_AND_NAME', %s)""", (job["import_id"], si_id))

    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "never belonged in the master", "confirm_si_id": si_id})
    assert r.status_code == 200, r.text
    kept = conn.execute(
        "SELECT raw_item, matched_si_id FROM estimate.import_row WHERE import_id = %s AND row_no = 1",
        (job["import_id"],)).fetchone()
    assert kept is not None, "the import row is a record of what happened and stays"
    assert kept["matched_si_id"] is None, "it just stops naming the item"


def test_moving_from_service_activity_to_no_capability_link_is_refused(client, conn, steward, approved):
    """A SERVICE_ACTIVITY row excludes the item from the effective view, so the
    view reports "nothing" for it. Reading that as "it maps to nothing" would let
    a contradiction in through the back door."""
    item = _bridged_item(conn)
    client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
               json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    r = client.post(f"/api/mapping/capability-classifications/{item['si_id']}/decision", headers=steward,
                    json={"decision": "APPROVE"})
    assert r.status_code == 200, r.text
    assert client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]["sub_cap_ids"] == []

    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "NO_CAPABILITY_LINK", "reason": "it maps to nothing"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "CLASSIFICATION_CONTRADICTS_MAPPING"
    assert r.json()["detail"]["sub_cap_ids"]          # it names what it would in fact resolve to


def test_no_capability_link_is_accepted_on_an_item_whose_group_has_no_approved_bridge(client, conn, steward):
    """No `approved` fixture: nothing is on the rails, so the item genuinely
    resolves to nothing and the classification is the record of that."""
    si_id = _deletable(conn)
    r = client.put(f"{MAINT}/{si_id}/classification", headers=steward,
                   json={"classification": "NO_CAPABILITY_LINK", "reason": "the catalogue has no home for it"})
    assert r.status_code == 200 and r.json()["classification"] == "NO_CAPABILITY_LINK"


def test_a_search_is_for_the_literal_text_typed(client, steward):
    """%, _ and \\ are LIKE metacharacters. Unescaped, a search for "%" would
    return all 387 items — which looks like a working search and is a lie about
    what matched. Escaped, it finds the one item that really does contain one."""
    everything = client.get(MAINT, headers=steward).json()["total"]
    assert everything == 387
    assert client.get(f"{MAINT}?q=%25", headers=steward).json()["total"] == 1
    assert client.get(f"{MAINT}?q=_", headers=steward).json()["total"] == 1
    # while the text people do type still matches
    assert client.get(f"{MAINT}?q=SI-DC-", headers=steward).json()["total"] > 1


def test_a_negative_offset_cannot_reach_past_the_start_of_the_list(client, steward):
    assert client.get(f"{MAINT}?offset=-5", headers=steward).status_code == 200
