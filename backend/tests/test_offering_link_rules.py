"""AC-N04 / AC-N05 — the database refuses what the contract forbids (contract AC-23/AC-24; relationship rules R1–R4).

Negative writes against offering.scope_item_mapping and offering.scope_item_link,
each answered by a named rule: the composite keys (R1–R4), the status CHECKs,
the validator trigger, the GTM tech stack and the rule-change guard. Every
reference row passes the same trigger — the seed is the proof — and
`test_ac23_every_reference_row_passes_the_validator` re-asserts it by re-saving
each row in place. The primary link is written through from the decision by the
database; a link that no longer fits goes to the link history, never silently.
"""
import psycopg
import pytest

DMOD_CAP = "OFF-DMOD.C01"


def _write(conn, si_id, **cols):
    base = dict(status="PRODUCTISED", offering_id=None, sub_offering_id=None, capability_id=None, gap_cluster_id=None, service_type=None,
                confidence="H", method="SME", mapping_version="test", origin="USER", proposed_by="test", override_reason=None,
                rationale="test", decision_status="FINAL")
    base.update(cols)
    conn.execute("DELETE FROM offering.scope_item_mapping WHERE si_id = %s", (si_id,))
    conn.execute(
        """INSERT INTO offering.scope_item_mapping
             (si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, method, mapping_version, origin, proposed_by,
              override_reason, rationale, decision_status)
           VALUES (%(si)s, %(status)s, %(offering_id)s, %(sub_offering_id)s, %(capability_id)s, %(gap_cluster_id)s, %(service_type)s, %(confidence)s, %(method)s,
                   %(mapping_version)s, %(origin)s, %(proposed_by)s, %(override_reason)s, %(rationale)s, %(decision_status)s)""",
        {"si": si_id, **base})


def _link(conn, si_id, offering_id, link_type="DELIVERS", capability_id=None, sub_offering_id=None, is_primary=False):
    conn.execute(
        """INSERT INTO offering.scope_item_link (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_version, origin, proposed_by)
           VALUES (%s, %s, %s, %s, %s, 'M', %s, 'test', 'USER', 'test')""",
        (si_id, offering_id, sub_offering_id, capability_id, link_type, is_primary))


def _refused(conn, pattern, fn, *args, **kwargs):
    with conn.transaction():
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                fn(conn, *args, **kwargs)
        assert pattern in str(exc.value), str(exc.value)


def _violations(conn, si_id=None):
    return conn.execute("SELECT si_id, violation FROM offering.v_relationship_violations WHERE %s::text IS NULL OR si_id = %s ORDER BY 1, 2", (si_id, si_id)).fetchall()


def test_ac23_every_reference_row_passes_the_validator(conn):
    """Re-saving every decision through the trigger: the platform guard, the
    stack and the routing agreement hold for all 257 productised decisions;
    the primary links are re-synced and still agree."""
    conn.execute("UPDATE offering.scope_item_mapping SET rationale = rationale")
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping").fetchone()["n"] == 387
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link").fetchone()["n"] == 483
    assert _violations(conn) == [] and conn.execute("SELECT count(*) AS n FROM offering.v_mapping_link_mismatch").fetchone()["n"] == 0


def test_ac24_a_data_cloud_item_as_fscp_is_refused_whatever_the_reason(conn):
    for sid in ("SI-DC-018", "SI-DC-038", "SI-DC-057", "SI-DC-035"):
        _refused(conn, "is not allowed for platform Data Cloud", _write, sid, offering_id="OFF-FSCP", capability_id="OFF-FSCP.C01", override_reason="trying")


def test_ac24_an_offering_that_disagrees_with_its_rule_needs_an_override_reason(conn):
    # Financial Accounts routes to FSCP (R12); CCM is allowed for the platform but disagrees
    _refused(conn, "disagrees with routing rule R12", _write, "SI-FSC-069", offering_id="OFF-CCM", capability_id="OFF-CCM.C02")
    with conn.transaction():
        _write(conn, "SI-FSC-069", offering_id="OFF-CCM", capability_id="OFF-CCM.C02", override_reason="SME ruling 2026-10-06")
        row = conn.execute("SELECT offering_id, rule_id, override_reason FROM offering.scope_item_mapping WHERE si_id = 'SI-FSC-069'").fetchone()
        assert row["offering_id"] == "OFF-CCM" and row["override_reason"] == "SME ruling 2026-10-06"
        assert row["rule_id"] == "R12"   # the rule that WOULD have decided is still recorded beside the override
        # the primary link was written through from the decision
        prim = conn.execute("SELECT offering_id, capability_id, is_primary, link_type FROM offering.scope_item_link WHERE si_id = 'SI-FSC-069' AND is_primary").fetchone()
        assert (prim["offering_id"], prim["capability_id"], prim["link_type"]) == ("OFF-CCM", "OFF-CCM.C02", "DELIVERS")
        assert _violations(conn, "SI-FSC-069") == []


def test_r3_a_capability_from_another_offering_is_refused(conn):
    _refused(conn, "scope_item_mapping_capability_id_offering_id_fkey", _write, "SI-DC-018", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id="OFF-FSCP.C01")
    _refused(conn, "scope_item_link_capability_id_offering_id_fkey", _link, "SI-DC-037", "OFF-PCE", capability_id="OFF-FSCP.C01")


def test_r2_a_data_product_belongs_to_data_modernization_only(conn):
    # a data product named under another offering
    _refused(conn, "scope_item_mapping_check1", _write, "SI-FSC-069", offering_id="OFF-FSCP", sub_offering_id="OFF-DMOD-D01", capability_id="OFF-FSCP.C01")
    # a Data Modernization decision without its data product
    _refused(conn, "scope_item_mapping_check1", _write, "SI-DC-018", offering_id="OFF-DMOD", capability_id=DMOD_CAP)
    # a data product named as if it were the offering (R1)
    _refused(conn, "is not allowed for platform", _write, "SI-DC-018", offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP)   # no rule routes to a data product (R1 before the FK)
    _refused(conn, "offering_id_offering_level_fkey", _link, "SI-CHM-001", "OFF-DMOD-D01", link_type="ENABLES")   # a practice label passes the stack; the FK says R1
    # the right shape passes, and the primary link carries all three fields
    with conn.transaction():
        _write(conn, "SI-DC-018", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D08", capability_id=DMOD_CAP)
        prim = conn.execute("SELECT offering_id, sub_offering_id, capability_id FROM offering.scope_item_link WHERE si_id = 'SI-DC-018' AND is_primary").fetchone()
        assert (prim["offering_id"], prim["sub_offering_id"], prim["capability_id"]) == ("OFF-DMOD", "OFF-DMOD-D08", DMOD_CAP)
    # a DELIVERS link to Data Modernization names a data product; to any other offering none
    _refused(conn, "scope_item_link_check", _link, "SI-DC-037", "OFF-DMOD", capability_id=DMOD_CAP)
    _refused(conn, "scope_item_link_check", _link, "SI-DC-037", "OFF-PCE", capability_id="OFF-PCE.C01", sub_offering_id="OFF-DMOD-D01")


def test_the_four_statuses_carry_exactly_what_they_mean(conn):
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="PRODUCTISED", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=None)
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="GAP", gap_cluster_id="GC-SEC", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP)
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="ENABLING", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP)
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="GAP", gap_cluster_id=None)
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="DELIVERY_SERVICE")
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", status="DELIVERY_SERVICE", service_type="TRAINING", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP)
    _refused(conn, "PRODUCTISED_SERVICE is the GTM-sold exception", _write, "SI-DC-018", status="DELIVERY_SERVICE", service_type="PRODUCTISED_SERVICE")
    _refused(conn, "scope_item_mapping_check", _write, "SI-DC-018", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP, service_type="TRAINING")
    with conn.transaction():
        _write(conn, "SI-DC-018", status="GAP", gap_cluster_id="GC-SEC")
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = 'SI-DC-018'").fetchone()["n"] == 0   # a gap keeps no link
        _write(conn, "SI-DC-018", status="DELIVERY_SERVICE", service_type="TRAINING")
        row = conn.execute("SELECT status, service_type, offering_id FROM offering.scope_item_mapping WHERE si_id = 'SI-DC-018'").fetchone()
        assert (row["status"], row["service_type"], row["offering_id"]) == ("DELIVERY_SERVICE", "TRAINING", None)
        assert _violations(conn, "SI-DC-018") == []


def test_an_enabling_decision_needs_an_enables_link_and_a_gap_is_not_routed_or_guarded(conn):
    # a Data Migration item: nothing is productised there (no guard row), but enabling and gap rows are fine
    with conn.transaction():
        _write(conn, "SI-DMG-001", status="GAP", gap_cluster_id="GC-SEC")
        assert _violations(conn, "SI-DMG-001") == []
        _write(conn, "SI-DMG-001", status="ENABLING")
        # R-rules: an enabling item must enable something — the view says so until a link is written
        assert [v["violation"] for v in _violations(conn, "SI-DMG-001")] == ["enabling item has no ENABLES link"]
        _link(conn, "SI-DMG-001", "OFF-DLP", link_type="ENABLES")   # Data Migration is a practice label: in every stack
        assert _violations(conn, "SI-DMG-001") == []
    # an ENABLES link names neither a capability nor a data product, and is never primary
    _refused(conn, "scope_item_link_check", _link, "SI-DMG-001", "OFF-DLP", link_type="ENABLES", capability_id="OFF-DLP.C01")
    _refused(conn, "scope_item_link_check1", _link, "SI-DMG-001", "OFF-DLP", link_type="ENABLES", is_primary=True)


def test_a_retired_gap_cluster_is_history_not_a_choice(conn):
    with conn.transaction():
        conn.execute("RESET ROLE")   # the clusters are the contract's: only the loader (the connection owner) retires one
        conn.execute("UPDATE offering.gap_cluster SET is_active = false, retired_version = 'test' WHERE gap_cluster_id = 'GC-SEC'")
        conn.execute("SET ROLE estimator_app")
        _refused(conn, "Gap cluster GC-SEC is retired", _write, "SI-DMG-001", status="GAP", gap_cluster_id="GC-SEC")
        # a decision already standing on it is not broken by the retirement: re-saving it unchanged passes
        conn.execute("UPDATE offering.scope_item_mapping SET rationale = rationale WHERE gap_cluster_id = 'GC-SEC'")
        assert conn.execute("SELECT count(*) AS n FROM offering.v_dq_on_inactive_gap").fetchone()["n"] > 0


def test_ac_m08_a_link_outside_the_offering_s_tech_stack_is_refused(conn):
    # Data Cloud is not in Contact Center Modernization's GTM stack: not as a
    # decision (the guard says so first), not as a secondary link (the stack says so)
    _refused(conn, "is not allowed for platform Data Cloud", _write, "SI-DC-018", offering_id="OFF-CCM", capability_id="OFF-CCM.C02", override_reason="trying")
    _refused(conn, "is not in the offering tech stack", _link, "SI-DC-037", "OFF-CCM", capability_id="OFF-CCM.C02")
    # Change Management is a practice label, not a technology: it passes everywhere
    with conn.transaction():
        _write(conn, "SI-CHM-001", offering_id="OFF-SPOG", capability_id="OFF-SPOG.C01", override_reason="practice label probe")
        _link(conn, "SI-CHM-001", "OFF-DLP", capability_id="OFF-DLP.C01")
        assert _violations(conn, "SI-CHM-001") == []
    # one alias row registers a platform for every offering whose stack has it (AC-M08)
    with conn.transaction():
        conn.execute("INSERT INTO gsim.platform (platform_name, platform_abbr) VALUES ('Tableau', 'TBL')")
        assert conn.execute("SELECT offering.platform_in_stack('Tableau', 'OFF-DLP') AS ok").fetchone()["ok"] is False
        conn.execute("INSERT INTO offering.platform_alias (gsim_platform, platform_id, registered_by) VALUES ('Tableau', 'PLT-TBL', 'test')")
        ok = {r["offering_id"] for r in conn.execute("SELECT offering_id FROM offering.offering_tech_stack WHERE gsim_platform = 'Tableau'").fetchall()}
        assert "OFF-DLP" in ok and "OFF-AGW" in ok
        assert conn.execute("SELECT offering.platform_in_stack('nCino', 'OFF-PCE') AS ok").fetchone()["ok"] is False


def test_the_trigger_records_the_deciding_rule_when_the_caller_left_it_blank(conn):
    with conn.transaction():
        _write(conn, "SI-DC-037", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D01", capability_id=DMOD_CAP)
        assert conn.execute("SELECT rule_id FROM offering.scope_item_mapping WHERE si_id = 'SI-DC-037'").fetchone()["rule_id"] == "R06"


def test_the_primary_link_follows_the_decision_and_a_link_that_no_longer_fits_goes_to_history(conn):
    """0016 sync_primary_link: the decision row is what a person approves; the
    database keeps exactly one primary DELIVERS row in step with it. When the
    decision changes kind the rows of the other kind are removed — to
    offering.scope_item_link_history, under the actor's name — never silently."""
    conn.execute("SELECT set_config('offering.actor', 'tester', true), set_config('offering.reason', 'rules test', true)")
    before = conn.execute("SELECT count(*) AS n FROM offering.scope_item_link_history").fetchone()["n"]
    # SI-FSC-013: CCM primary + DAO and DLP secondary DELIVERS; becomes ENABLING → every DELIVERS row goes, an ENABLES row must exist
    with conn.transaction():
        conn.execute("UPDATE offering.scope_item_mapping SET status = 'ENABLING', offering_id = NULL, capability_id = NULL, rule_id = NULL WHERE si_id = 'SI-FSC-013'")
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = 'SI-FSC-013' AND link_type = 'DELIVERS'").fetchone()["n"] == 0
        gone = conn.execute("SELECT removed_by, reason, count(*) AS n FROM offering.scope_item_link_history WHERE si_id = 'SI-FSC-013' GROUP BY 1, 2").fetchone()
        assert gone["n"] == 3 and gone["removed_by"] == "tester" and gone["reason"] == "rules test"
        assert [v["violation"] for v in _violations(conn, "SI-FSC-013")] == ["enabling item has no ENABLES link"]
        _link(conn, "SI-FSC-013", "OFF-CCM", link_type="ENABLES")
        assert _violations(conn, "SI-FSC-013") == []
    # a productised decision moving to another target: the old primary goes to history, the new one is written
    with conn.transaction():
        conn.execute("UPDATE offering.scope_item_mapping SET sub_offering_id = 'OFF-DMOD-D08' WHERE si_id = 'SI-DC-037'")
        prim = conn.execute("SELECT sub_offering_id, is_primary FROM offering.scope_item_link WHERE si_id = 'SI-DC-037' AND link_type = 'DELIVERS' AND offering_id = 'OFF-DMOD'").fetchall()
        assert [(p["sub_offering_id"], p["is_primary"]) for p in prim] == [("OFF-DMOD-D08", True)]
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link_history WHERE si_id = 'SI-DC-037' AND sub_offering_id = 'OFF-DMOD-D01'").fetchone()["n"] == 1
        # the FSCP secondary stayed: it still fits a productised decision
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = 'SI-DC-037' AND offering_id = 'OFF-FSCP'").fetchone()["n"] == 1
        assert _violations(conn, "SI-DC-037") == [] and conn.execute("SELECT count(*) AS n FROM offering.v_mapping_link_mismatch").fetchone()["n"] == 0
    # a decision moving to a target that already has a secondary link: that link becomes the primary, the old primary stays as secondary (both links stay)
    with conn.transaction():
        conn.execute("UPDATE offering.scope_item_link SET rationale = 'kept as secondary' WHERE si_id = 'SI-DC-050' AND is_primary")
        conn.execute("UPDATE offering.scope_item_mapping SET offering_id = 'OFF-PCE', sub_offering_id = NULL, capability_id = 'OFF-PCE.C01', override_reason = 'test swap' WHERE si_id = 'SI-DC-050'")
        rows = conn.execute("SELECT offering_id, is_primary FROM offering.scope_item_link WHERE si_id = 'SI-DC-050' AND link_type = 'DELIVERS' ORDER BY is_primary DESC").fetchall()
        assert [(r["offering_id"], r["is_primary"]) for r in rows] == [("OFF-PCE", True), ("OFF-DMOD", False)]
        assert _violations(conn, "SI-DC-050") == []
    # a decision deleted takes its links to history
    with conn.transaction():
        conn.execute("DELETE FROM offering.scope_item_mapping WHERE si_id = 'SI-DC-038'")
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = 'SI-DC-038'").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link_history WHERE si_id = 'SI-DC-038'").fetchone()["n"] >= 1
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link_history").fetchone()["n"] > before
    # the history is never rewritten by the application role
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("DELETE FROM offering.scope_item_link_history")


def test_the_integrity_gate_view_sets_aside_only_the_worklist_row_kind(conn):
    """DEVIATIONS D-29.2: offering.v_integrity_violations is the package's two views with ONE row kind set
    aside — a published item with no decision (the reviewer's worklist). Everything else it carries."""
    assert conn.execute("SELECT count(*) AS n FROM offering.v_integrity_violations").fetchone()["n"] == 0
    ov = conn.execute("SELECT offering_integrity_violations, offering_relationship_violations, items_without_offering_link FROM offering.v_overview").fetchone()
    assert tuple(ov.values()) == (0, 0, 0)
    with conn.transaction():
        conn.execute("SELECT set_config('offering.actor', 'tester', true)")
        conn.execute("DELETE FROM offering.scope_item_mapping WHERE si_id = 'SI-CHM-001'")
        assert [v["violation"] for v in _violations(conn, "SI-CHM-001")] == ["published scope item has no offering decision"]
        assert conn.execute("SELECT count(*) AS n FROM offering.v_integrity_violations").fetchone()["n"] == 0
        assert conn.execute("SELECT si_id FROM offering.v_dq_items_without_decision").fetchone()["si_id"] == "SI-CHM-001"
        # a real violation reaches the gate view: an enabling decision with nothing it enables
        _write(conn, "SI-DMG-001", status="ENABLING")
        rows = conn.execute("SELECT si_id, violation, source FROM offering.v_integrity_violations").fetchall()
        assert [(r["si_id"], r["violation"], r["source"]) for r in rows] == [("SI-DMG-001", "enabling item has no ENABLES link", "v_relationship_violations")]
        # and the overview counts the gate, the package's view and the worklist apart
        ov = conn.execute("SELECT offering_integrity_violations, offering_relationship_violations, items_without_offering_link FROM offering.v_overview").fetchone()
        assert (ov["offering_integrity_violations"], ov["offering_relationship_violations"], ov["items_without_offering_link"]) == (1, 2, 1)


def test_every_api_write_signs_the_link_history_with_the_person(client, conn):
    """DEVIATIONS D-29.1: no history row is ever signed by the database role."""
    from conftest import grant
    reviewer = {"X-Dev-User": "history.reviewer@zennify.com"}
    grant(conn, reviewer["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    client.post("/api/offering-review/items/SI-FSC-013/decision", headers=reviewer, json={"decision": "APPROVE"})
    r = client.put("/api/offering-review/items/SI-FSC-013", headers=reviewer, json={"link_status": "GAP", "gap_cluster_id": "GC-SEC", "confidence": "H", "reason": "history probe"})
    assert r.status_code == 200, r.text
    r = client.post("/api/offering-review/rulings/R1-INTEGRATION", headers=reviewer, json={"decision": "GAP", "note": "history probe"})
    assert r.status_code == 200, r.text
    touched = ["SI-FSC-013", "SI-FSC-038", "SI-MS-001", "SI-MS-002", "SI-MS-006", "SI-MS-007", "SI-MS-008", "SI-MS-009", "SI-MS-010"]
    rows = conn.execute("SELECT removed_by, reason FROM offering.scope_item_link_history WHERE si_id = ANY(%s)", (touched,)).fetchall()
    assert rows and {r["removed_by"] for r in rows} == {reviewer["X-Dev-User"]}, rows
    assert all(r["reason"] for r in rows)


def test_one_link_per_target_and_one_primary_per_item(conn):
    _refused(conn, "one_link_per_target", _link, "SI-DC-037", "OFF-FSCP", capability_id="OFF-FSCP.C01")
    _refused(conn, "one_primary_per_item", _link, "SI-DC-037", "OFF-FSCP", capability_id="OFF-FSCP.C02", is_primary=True)


def test_a_deal_has_at_most_one_lead_offering_and_is_sold_as_productised_offerings(conn, client, writer):
    from conftest import make_estimate
    est, _ = make_estimate(client)
    conn.execute("INSERT INTO offering.estimate_deal_offering (estimate_id, offering_id, is_lead, added_by) VALUES (%s, 'OFF-DMOD', true, 'test')", (est,))
    with pytest.raises(psycopg.Error) as exc:
        with conn.transaction():
            conn.execute("INSERT INTO offering.estimate_deal_offering (estimate_id, offering_id, is_lead, added_by) VALUES (%s, 'OFF-PCE', true, 'test')", (est,))
    assert "estimate_deal_offering_one_lead" in str(exc.value)
    with pytest.raises(psycopg.Error) as exc:
        with conn.transaction():
            conn.execute("INSERT INTO offering.estimate_deal_offering (estimate_id, offering_id, is_lead, added_by) VALUES (%s, 'OFF-DMOD-D01', false, 'test')", (est,))
    assert "offering_id_offering_level_fkey" in str(exc.value)


def test_the_application_role_cannot_delete_a_rule_or_rewrite_the_contract(conn):
    for stmt in ("DELETE FROM offering.routing_rule WHERE rule_id = 'R01'",
                 "INSERT INTO offering.offering (offering_id, offering_name, short_code, offering_level, source) VALUES ('OFF-X', 'x', 'X', 'OFFERING', 't')",
                 "INSERT INTO offering.offering_capability (capability_id, offering_id, capability_name, description) VALUES ('OFF-PCE.C99', 'OFF-PCE', 'x', 'x')",
                 "DELETE FROM offering.gap_cluster WHERE gap_cluster_id = 'GC-SEC'",
                 "DELETE FROM offering.service_rule WHERE rule_id = 'S01'",
                 "INSERT INTO offering.offering_platform_stack (offering_id, platform_id, source_version) VALUES ('OFF-PCE', 'PLT-NCINO', 'test')",
                 "DELETE FROM offering.platform_alias WHERE gsim_platform = 'Data Cloud'",
                 "DELETE FROM offering.reference_change"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute(stmt)
    # and may retire one that no reference item stands behind — a data change, audited by the endpoint that does it
    with conn.transaction():
        conn.execute("UPDATE offering.routing_rule SET is_active = false WHERE rule_id = 'R12a'")


def test_ac_m09_retiring_a_rule_the_reference_stands_on_is_refused(conn):
    """Retiring or changing a rule is guarded like loading one: the active
    rules must still reproduce 257/257 productised offerings and 35/35
    delivery services with 0 false positives."""
    for stmt, words in (("UPDATE offering.routing_rule SET is_active = false WHERE rule_id = 'R07'", "244 of 257 productised"),
                        ("UPDATE offering.service_rule SET is_active = false WHERE rule_id = 'S03'", "delivery services"),
                        ("UPDATE offering.routing_rule SET offering_id = 'OFF-DAO' WHERE rule_id = 'R07'", "Rule change refused")):
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute(stmt)
        assert "Rule change refused" in str(exc.value) and words in str(exc.value), str(exc.value)
    # R1 on a routing rule: never a data product
    with pytest.raises(psycopg.Error) as exc:
        with conn.transaction():
            conn.execute("UPDATE offering.routing_rule SET offering_id = 'OFF-DMOD-D01' WHERE rule_id = 'R12a'")
    assert "routing_rule_offering_is_productised" in str(exc.value)
    r = conn.execute("SELECT * FROM offering.rules_reproduce_reference()").fetchone()
    assert (r["routing_ok"], r["routing_total"], r["service_ok"], r["service_total"], r["service_false_positives"]) == (257, 257, 35, 35, 0)


def test_a_review_of_an_unchanged_decision_is_not_re_validated_but_a_change_is(conn):
    # a review (approve, reject, confirm) re-saves the row with its decision
    # unchanged, so it passes whatever the rules say today ...
    with conn.transaction():
        conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'REJECTED', reviewed_by = 't', reviewed_at = now() WHERE si_id = 'SI-FSC-013'")
        conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'APPROVED', capability_confirmed = true WHERE si_id = 'SI-FSC-013'")
        # ... and the primary link carries the review state with it
        assert conn.execute("SELECT mapping_status FROM offering.scope_item_link WHERE si_id = 'SI-FSC-013' AND is_primary").fetchone()["mapping_status"] == "APPROVED"
        # ... while a changed decision is validated against the rules as they stand now
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute("UPDATE offering.scope_item_mapping SET offering_id = 'OFF-CCM', capability_id = 'OFF-CCM.C02', rule_id = NULL WHERE si_id = 'SI-FSC-069'")
        assert "disagrees with routing rule R12" in str(exc.value)


def test_a_companion_rule_names_a_capability_or_a_data_product(conn):
    conn.execute("RESET ROLE")
    try:
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute("INSERT INTO offering.companion_rule (rule_id, primary_target, companion_target, origin, evidence) VALUES ('T99', 'OFF-AGW.C01', 'OFF-NOPE.C01', 'CURATED', 'test')")
        assert "is neither a capability nor a data-product offering" in str(exc.value)
        with conn.transaction():
            conn.execute("INSERT INTO offering.companion_rule (rule_id, primary_target, companion_target, origin, evidence) VALUES ('T98', 'OFF-AGW.*', 'OFF-DMOD-D18', 'CURATED', 'test')")
    finally:
        conn.execute("SET ROLE estimator_app")
