"""Scope Item Maintenance — mapping an existing item by hand, and removing one.

Two rules run through all of it. A mapping is never wider than the item's own
Group, and the database enforces that whatever the API asks for. A removal is
either retirement, which keeps the row so everything pointing at it still
resolves, or a permanent deletion, which is refused while anything still points
at it — so a delete never rewrites an estimate's frozen attribution to make
itself possible.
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

def test_deletion_is_refused_while_an_estimate_line_points_at_the_item(client, writer, steward, approved):
    _, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 1})
    r = client.request("DELETE", f"{MAINT}/SI-DC-037", headers=steward,
                       json={"reason": "wrong item", "confirm_si_id": "SI-DC-037"})
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "SCOPE_ITEM_IN_USE"
    assert any(b["kind"] == "estimate_lines" and b["count"] == 1 for b in detail["blocking"])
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


def test_a_decided_pattern_change_still_blocks_because_a_person_decided_it(client, conn, steward, approved):
    si_id = _deletable(conn)
    conn.execute(
        """INSERT INTO insight.pattern_change (si_id, change_type, evidence, status, reviewed_by, reviewed_at)
           VALUES (%s, 'GSIM_HOURS_CHANGED', '{}', 'REVIEWED', 'steward@zennify.com', now())""", (si_id,))
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "never belonged in the master", "confirm_si_id": si_id})
    assert r.status_code == 409
    blocking = r.json()["detail"]["blocking"]
    assert any(b["kind"] == "pattern_changes_decided" and b["count"] == 1 for b in blocking)
    assert conn.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()


def test_the_list_says_which_items_can_be_deleted_and_why_not(client, conn, writer, steward, approved):
    """Before this, the only way to learn whether an item could be deleted was
    to open it. On Development 299 of 388 could be, and the first page of the
    list happened to be items that had all been used — so the answer looked
    like "there is no delete button at all"."""
    used = "SI-DC-037"
    _, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": used, "quantity": 1})
    free = _deletable(conn)

    # fetched by identifier: the list is paged, and a deletable item can sit
    # well beyond the first page
    def row(si):
        found = client.get(f"{MAINT}?q={si}", headers=steward).json()["scope_items"]
        return next(r for r in found if r["si_id"] == si)

    assert row(used)["can_delete"] is False
    assert "used in estimates" in row(used)["in_use_because"]
    assert row(free)["can_delete"] is True
    assert row(free)["in_use_because"] is None


def test_the_list_filters_to_what_can_be_deleted(client, conn, writer, steward, approved):
    used = "SI-DC-037"
    _, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": used, "quantity": 1})

    can = client.get(f"{MAINT}?deletable=true&limit=200", headers=steward).json()
    cannot = client.get(f"{MAINT}?deletable=false&limit=200", headers=steward).json()
    every = client.get(f"{MAINT}?limit=1", headers=steward).json()

    assert all(r["can_delete"] for r in can["scope_items"])
    assert not any(r["can_delete"] for r in cannot["scope_items"])
    assert used in [r["si_id"] for r in cannot["scope_items"]]
    assert used not in [r["si_id"] for r in can["scope_items"]]
    # the two halves account for every item, which is what makes the count honest
    assert can["total"] + cannot["total"] == every["total"]


def test_an_item_the_list_calls_deletable_actually_deletes(client, conn, steward, approved):
    """The column is a promise. This is the test that it is kept."""
    listed = client.get(f"{MAINT}?deletable=true&limit=1", headers=steward).json()["scope_items"]
    assert listed, "no deletable item to test with"
    si_id = listed[0]["si_id"]
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "the list said this could go", "confirm_si_id": si_id})
    assert r.status_code == 200, r.text


def test_an_item_the_list_calls_undeletable_is_actually_refused(client, conn, writer, steward, approved):
    _, revision_id = make_estimate(client)
    client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 1})
    listed = client.get(f"{MAINT}?deletable=false&limit=200", headers=steward).json()["scope_items"]
    si_id = next(r["si_id"] for r in listed if r["si_id"] == "SI-DC-037")
    r = client.request("DELETE", f"{MAINT}/{si_id}", headers=steward,
                       json={"reason": "should not be allowed", "confirm_si_id": si_id})
    assert r.status_code == 409


# ---------------- manual mapping ----------------

def test_mapping_read_offers_the_group_bridge_as_the_set_it_may_be_bound_to(client, conn, steward, approved):
    item = _bridged_item(conn)
    body = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()
    assert body["scope_item"]["si_id"] == item["si_id"]
    assert len(body["legal_set"]) == item["subs"]
    assert all(c["group_approved"] for c in body["legal_set"])
    assert body["mapping"]["basis"] == "GROUP_INHERITED"


def test_mapping_an_item_narrows_it_to_what_was_chosen(client, conn, steward, approved):
    item = _bridged_item(conn)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    chosen = [legal[0]["sub_cap_id"]]

    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                   json={"sub_cap_ids": chosen, "reason": "this item only does identity resolution"})
    assert r.status_code == 200
    body = r.json()
    assert body["l4_rows_written"] >= 1
    assert body["mapping"]["sub_cap_ids"] == chosen
    assert body["mapping"]["basis"] == "ITEM_SUBSET"

    # the rows are the item's own, approved, and carry the reason
    rows = conn.execute(
        "SELECT mapping_status::text AS s, rationale, reviewed_by FROM mapping.scope_item_feature_link WHERE si_id = %s",
        (item["si_id"],),
    ).fetchall()
    assert rows and all(x["s"] == "APPROVED" for x in rows)
    assert all(x["rationale"] == "this item only does identity resolution" for x in rows)
    assert all(x["reviewed_by"] == "steward@zennify.com" for x in rows)

    # and the trace the whole application reads agrees
    trace = client.get(f"/api/scope-items/{item['si_id']}/capabilities", headers=TESTER).json()
    assert sorted({c["sub_cap_id"] for c in trace["capabilities"]}) == sorted(chosen)


def test_mapping_replaces_rather_than_accumulates(client, conn, steward, approved):
    item = _bridged_item(conn, min_subs=3)
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    first = [legal[0]["sub_cap_id"]]
    second = [legal[1]["sub_cap_id"]]
    client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward, json={"sub_cap_ids": first, "reason": "a"})
    r = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward, json={"sub_cap_ids": second, "reason": "b"})
    assert r.json()["mapping"]["sub_cap_ids"] == second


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
        "SELECT detail FROM audit.audit_event WHERE action = 'SET_SCOPE_ITEM_MAPPING' AND entity_id = %s",
        (item["si_id"],),
    ).fetchone()
    assert row["detail"]["after_sub_cap_ids"] == chosen
    assert len(row["detail"]["before_sub_cap_ids"]) == item["subs"]
    assert row["detail"]["reason"] == "narrowed after review"


def test_the_offerings_follow_the_mapping_rather_than_being_set(client, conn, steward, approved):
    item = _bridged_item(conn, min_subs=3)
    before = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]["offerings"]
    legal = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["legal_set"]
    after = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                       json={"sub_cap_ids": [legal[0]["sub_cap_id"]], "reason": "narrowed"}).json()["mapping"]["offerings"]
    assert {o["offering_id"] for o in after} <= {o["offering_id"] for o in before}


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
    bound = client.put(f"{MAINT}/{item['si_id']}/mapping", headers=steward,
                       json={"sub_cap_ids": [candidate["sub_cap_id"]], "reason": "it is what this item does"})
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

def test_a_service_activity_reaches_no_capability_and_no_offering(client, conn, steward, approved):
    item = _bridged_item(conn)
    before = client.get(f"{MAINT}/{item['si_id']}/mapping", headers=steward).json()["mapping"]
    assert before["sub_cap_ids"]

    r = client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
                   json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
    assert r.status_code == 200
    assert r.json()["mapping"]["sub_cap_ids"] == []
    assert r.json()["mapping"]["offerings"] == []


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


def test_the_estimate_journal_blocks_a_delete_even_after_the_line_itself_went(client, writer, steward, approved):
    """The line can be removed; the append-only event naming the item cannot.
    Deleting the item would leave that record pointing at nothing, and there is
    no correcting it afterwards — so it is a blocker in its own right."""
    _, revision_id = make_estimate(client)
    line = client.post(f"/api/revisions/{revision_id}/lines", headers=TESTER,
                       json={"si_id": "SI-DC-037", "quantity": 1}).json()
    client.delete(f"/api/lines/{line['line_id']}", headers=TESTER)

    detail = client.get(f"{MAINT}/SI-DC-037", headers=steward).json()
    assert detail["dependants"]["estimate_lines"] == 0
    assert detail["dependants"]["estimate_events"] >= 1
    assert detail["can_delete"] is False

    r = client.request("DELETE", f"{MAINT}/SI-DC-037", headers=steward,
                       json={"reason": "wrong item", "confirm_si_id": "SI-DC-037"})
    assert r.status_code == 409
    assert any(b["kind"] == "estimate_events" for b in r.json()["detail"]["blocking"])


def test_moving_from_service_activity_to_no_capability_link_is_refused(client, conn, steward, approved):
    """A SERVICE_ACTIVITY row excludes the item from the effective view, so the
    view reports "nothing" for it. Reading that as "it maps to nothing" would let
    a contradiction in through the back door."""
    item = _bridged_item(conn)
    client.put(f"{MAINT}/{item['si_id']}/classification", headers=steward,
               json={"classification": "SERVICE_ACTIVITY", "reason": "sold as delivery work"})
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
