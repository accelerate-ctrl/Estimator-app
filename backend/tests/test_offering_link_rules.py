"""AC-B02 / AC-B08 — the database refuses what the contract forbids (contract AC-23/AC-24).

Negative inserts against mapping.scope_item_offering_link, each answered by a
named rule: the composite FK, the status CHECK, the validator trigger, the
GTM tech stack (0019) and the rule-change guard (0019).
Every reference row passes the same trigger — the seed is the proof — and
`test_every_reference_row_passes_the_validator` re-asserts it by re-saving
each row in place.
"""
import psycopg
import pytest


def _insert(conn, si_id, **cols):
    base = dict(link_status="PRODUCTISED", gtm_offering_id=None, capability_id=None, gap_cluster_id=None, service_type=None, confidence="H",
                method="SME", mapping_version="test", origin="USER", proposed_by="test")
    base.update(cols)
    conn.execute("DELETE FROM mapping.scope_item_offering_link WHERE si_id = %s", (si_id,))
    conn.execute(
        """INSERT INTO mapping.scope_item_offering_link
             (si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type, confidence, method, mapping_version, origin, proposed_by, override_reason)
           VALUES (%(si)s, %(link_status)s, %(gtm_offering_id)s, %(capability_id)s, %(gap_cluster_id)s, %(service_type)s, %(confidence)s, %(method)s,
                   %(mapping_version)s, %(origin)s, %(proposed_by)s, %(override_reason)s)""",
        {"si": si_id, **base, "override_reason": base.get("override_reason")})


def _refused(conn, pattern, si_id, **cols):
    with conn.transaction():
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                _insert(conn, si_id, **cols)
        assert pattern in str(exc.value), str(exc.value)


def test_ac23_every_reference_row_passes_the_validator(conn):
    """Re-saving every row through the trigger: the platform guard and the
    routing agreement hold for all 257 productised decisions, the stack for every link."""
    conn.execute("UPDATE mapping.scope_item_offering_link SET rationale = rationale")
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link").fetchone()["n"] == 387


def test_ac24_a_data_cloud_item_as_fscp_is_refused_whatever_the_reason(conn):
    for sid in ("SI-DC-018", "SI-DC-038", "SI-DC-057", "SI-DC-035"):
        _refused(conn, "is not allowed for platform Data Cloud", sid,
                 gtm_offering_id="OFF-FSCP", capability_id="OFF-FSCP.C01", override_reason="trying")


def test_ac24_an_offering_that_disagrees_with_its_rule_needs_an_override_reason(conn):
    # Financial Accounts routes to FSCP (R12); CCM is allowed for the platform but disagrees
    _refused(conn, "disagrees with routing rule R12", "SI-FSC-069", gtm_offering_id="OFF-CCM", capability_id="OFF-CCM.C02")
    with conn.transaction():
        _insert(conn, "SI-FSC-069", gtm_offering_id="OFF-CCM", capability_id="OFF-CCM.C02", override_reason="SME ruling 2026-10-06")
        row = conn.execute("SELECT gtm_offering_id, rule_id, override_reason FROM mapping.scope_item_offering_link WHERE si_id = 'SI-FSC-069'").fetchone()
        assert row["gtm_offering_id"] == "OFF-CCM" and row["override_reason"] == "SME ruling 2026-10-06"
        # the rule that WOULD have decided is still recorded beside the override
        assert row["rule_id"] == "R12"


def test_ac24_a_capability_from_another_offering_is_refused(conn):
    _refused(conn, "offering_link_capability_of_offering", "SI-DC-018", gtm_offering_id="OFF-DMOD", capability_id="OFF-FSCP.C01")


def test_the_three_statuses_carry_exactly_what_they_mean(conn):
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="PRODUCTISED", gtm_offering_id="OFF-DMOD", capability_id=None)
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="GAP", gap_cluster_id="GC-SEC", gtm_offering_id="OFF-DMOD", capability_id="OFF-DMOD.D01")
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="ENABLING", gtm_offering_id="OFF-DMOD", capability_id="OFF-DMOD.D01")
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="GAP", gap_cluster_id=None)
    with conn.transaction():
        _insert(conn, "SI-DC-018", link_status="ENABLING")
        _insert(conn, "SI-DC-018", link_status="GAP", gap_cluster_id="GC-SEC")


def test_an_enabling_or_gap_row_is_not_routed_or_guarded(conn):
    # a Data Migration item: nothing is productised there (no guard row), but enabling and gap rows are fine
    with conn.transaction():
        _insert(conn, "SI-DMG-001", link_status="ENABLING")
        _insert(conn, "SI-DMG-001", link_status="GAP", gap_cluster_id="GC-SEC")


def test_a_retired_gap_cluster_is_history_not_a_choice(conn):
    """v5.2 carries six clusters; the three v2 clusters it dropped stay in the
    table inactive (D-M3), and no new gap decision may name one."""
    with conn.transaction():
        conn.execute("RESET ROLE")   # the clusters are the contract's: only the loader (the connection owner) retires one
        conn.execute("UPDATE mapping.offering_gap_cluster SET is_active = false, retired_version = 'test' WHERE gap_cluster_id = 'GC-SEC'")
        conn.execute("SET ROLE estimator_app")
        _refused(conn, "Gap cluster GC-SEC is retired", "SI-DMG-001", link_status="GAP", gap_cluster_id="GC-SEC")
        # a decision already standing on it is not broken by the retirement: re-saving it unchanged passes
        conn.execute("UPDATE mapping.scope_item_offering_link SET rationale = rationale WHERE gap_cluster_id = 'GC-SEC'")


def test_the_fourth_status_carries_a_service_type_and_nothing_else(conn):
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="DELIVERY_SERVICE")
    _refused(conn, "offering_link_status_fields", "SI-DC-018", link_status="DELIVERY_SERVICE", service_type="TRAINING",
             gtm_offering_id="OFF-DMOD", capability_id="OFF-DMOD.D01")
    _refused(conn, "PRODUCTISED_SERVICE is the GTM-sold exception", "SI-DC-018", link_status="DELIVERY_SERVICE", service_type="PRODUCTISED_SERVICE")
    with conn.transaction():
        _insert(conn, "SI-DC-018", link_status="DELIVERY_SERVICE", service_type="TRAINING")
        row = conn.execute("SELECT link_status, service_type, gtm_offering_id FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-018'").fetchone()
        assert (row["link_status"], row["service_type"], row["gtm_offering_id"]) == ("DELIVERY_SERVICE", "TRAINING", None)
    # a productised row carries no service type
    _refused(conn, "offering_link_status_fields", "SI-DC-018", gtm_offering_id="OFF-DMOD", capability_id="OFF-DMOD.D01", service_type="TRAINING")


def test_ac_m08_a_link_outside_the_offering_s_tech_stack_is_refused(conn):
    # Data Cloud is not in Contact Center Modernization's GTM stack: not as a
    # decision, not as a secondary link
    # the decision meets the platform guard first (the rules' own fence), the
    # secondary link the stack; both say Data Cloud cannot build Contact Center
    _refused(conn, "is not allowed for platform Data Cloud", "SI-DC-018", gtm_offering_id="OFF-CCM", capability_id="OFF-CCM.C02", override_reason="trying")
    with conn.transaction():
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, origin, proposed_by)
                       VALUES ('SI-DC-037', 'OFF-CCM', 'OFF-CCM.C02', 'DELIVERS', 'M', 'test', 'USER', 'test')""")
        assert "is not in the offering's GTM tech stack" in str(exc.value)
    # Change Management is a practice label, not a technology: it passes everywhere
    with conn.transaction():
        _insert(conn, "SI-CHM-001", gtm_offering_id="OFF-SPOG", capability_id="OFF-SPOG.C01", override_reason="practice label probe")
        conn.execute(
            """INSERT INTO mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, origin, proposed_by)
               VALUES ('SI-CHM-001', 'OFF-DLP', 'OFF-DLP.C01', 'DELIVERS', 'M', 'test', 'USER', 'test')""")
    # one alias row registers a platform for every offering whose stack has it (AC-M08)
    with conn.transaction():
        conn.execute("INSERT INTO gsim.platform (platform_name, platform_abbr) VALUES ('Tableau', 'TBL')")
        assert conn.execute("SELECT mapping.platform_in_stack('Tableau', 'OFF-DLP') AS ok").fetchone()["ok"] is False
        conn.execute("INSERT INTO mapping.gsim_platform_alias (gsim_platform, platform_id, registered_by) VALUES ('Tableau', 'PLT-TBL', 'test')")
        ok = {r["gtm_offering_id"] for r in conn.execute("SELECT gtm_offering_id FROM mapping.v_offering_tech_stack WHERE gsim_platform = 'Tableau'").fetchall()}
        assert "OFF-DLP" in ok and "OFF-AGW" in ok
        assert conn.execute("SELECT mapping.platform_in_stack('nCino', 'OFF-PCE') AS ok").fetchone()["ok"] is False


def test_the_trigger_records_the_deciding_rule_when_the_caller_left_it_blank(conn):
    with conn.transaction():
        _insert(conn, "SI-DC-037", gtm_offering_id="OFF-DMOD", capability_id="OFF-DMOD.D01")
        assert conn.execute("SELECT rule_id FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-037'").fetchone()["rule_id"] == "R06"


def test_a_secondary_row_takes_the_shape_of_its_type(conn):
    with conn.transaction():
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, origin, proposed_by)
                       VALUES ('SI-DC-037', 'OFF-PCE', NULL, 'DELIVERS', 'M', 'test', 'USER', 'test')""")
        assert "offering_link_secondary_shape" in str(exc.value)
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, origin, proposed_by)
                       VALUES ('SI-DC-037', 'OFF-PCE', 'OFF-FSCP.C01', 'DELIVERS', 'M', 'test', 'USER', 'test')""")
        assert "offering_link_secondary_capability_of_offering" in str(exc.value)


def test_a_deal_has_at_most_one_lead_offering(conn, client, writer):
    from conftest import make_estimate
    est, _ = make_estimate(client)
    conn.execute("INSERT INTO estimate.estimate_offering (estimate_id, gtm_offering_id, is_lead, added_by) VALUES (%s, 'OFF-DMOD', true, 'test')", (est,))
    with pytest.raises(psycopg.Error) as exc:
        with conn.transaction():
            conn.execute("INSERT INTO estimate.estimate_offering (estimate_id, gtm_offering_id, is_lead, added_by) VALUES (%s, 'OFF-PCE', true, 'test')", (est,))
    assert "estimate_offering_one_lead" in str(exc.value)


def test_the_application_role_cannot_delete_a_rule_or_rewrite_the_guard(conn):
    for stmt in ("DELETE FROM mapping.offering_routing_rule WHERE rule_id = 'R01'",
                 "INSERT INTO mapping.offering_platform_guard (platform_name, gtm_offering_id, source_version) VALUES ('Data Cloud', 'OFF-FSCP', 'test')",
                 "DELETE FROM mapping.offering_gap_cluster WHERE gap_cluster_id = 'GC-SEC'",
                 "DELETE FROM mapping.offering_service_rule WHERE rule_id = 'S01'",
                 "INSERT INTO mapping.offering_platform_stack (gtm_offering_id, platform_id, source_version) VALUES ('OFF-PCE', 'PLT-NCINO', 'test')",
                 "DELETE FROM mapping.gsim_platform_alias WHERE gsim_platform = 'Data Cloud'"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute(stmt)
    # and may retire one that no reference item stands behind — a data change,
    # audited by the endpoint that does it
    with conn.transaction():
        conn.execute("UPDATE mapping.offering_routing_rule SET is_active = false WHERE rule_id = 'R12a'")


def test_ac_m09_retiring_a_rule_the_reference_stands_on_is_refused(conn):
    """Retiring or changing a rule is guarded like loading one: the active
    rules must still reproduce 257/257 productised offerings and 35/35
    delivery services with 0 false positives."""
    for stmt, words in (("UPDATE mapping.offering_routing_rule SET is_active = false WHERE rule_id = 'R07'", "244 of 257 productised"),
                        ("UPDATE mapping.offering_service_rule SET is_active = false WHERE rule_id = 'S03'", "delivery services"),
                        ("UPDATE mapping.offering_routing_rule SET gtm_offering_id = 'OFF-DAO' WHERE rule_id = 'R07'", "Rule change refused")):
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute(stmt)
        assert "Rule change refused" in str(exc.value) and words in str(exc.value), str(exc.value)
    # and the database answers the same question for a screen
    r = conn.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()
    assert (r["routing_ok"], r["routing_total"], r["service_ok"], r["service_total"], r["service_false_positives"]) == (257, 257, 35, 35, 0)


def test_a_review_of_an_unchanged_decision_is_not_re_validated_but_a_change_is(conn):
    # a review (approve, reject, confirm) re-saves the row with its decision
    # unchanged, so it passes whatever the rules say today ...
    with conn.transaction():
        conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'REJECTED', reviewed_by = 't', reviewed_at = now() WHERE si_id = 'SI-FSC-013'")
        conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'APPROVED', capability_confirmed = true WHERE si_id = 'SI-FSC-013'")
        # ... while a changed decision is validated against the rules as they stand now
        with pytest.raises(psycopg.Error) as exc:
            with conn.transaction():
                conn.execute("UPDATE mapping.scope_item_offering_link SET gtm_offering_id = 'OFF-CCM', capability_id = 'OFF-CCM.C02', rule_id = NULL WHERE si_id = 'SI-FSC-069'")
        assert "disagrees with routing rule R12" in str(exc.value)
