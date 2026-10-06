"""AC-B01..AC-B03 — the reference set as seeded (contract AC-01..AC-06 against migration 0016).

A fresh `make db-gate` loads the v5.2 contract's eight offerings, seventy
capabilities, six gap clusters, twenty routing rules, eleven service rules,
eight service types, the platform registry (21 platforms, 51 stack rows, 13
aliases → 31 pairs), ten companion rules, the platform guard and one decision
per Scope Item — every decision PROPOSED (PLAN.md §32.6 AC-M01). These tests read the seeded
database; nothing here approves anything.
"""
import re


def test_ac_b01_counts_and_states(conn):
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_offering").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_offering_capability").fetchone()["n"] == 70
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_gap_cluster WHERE is_active").fetchone()["n"] == 6
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_routing_rule WHERE is_active").fetchone()["n"] == 20
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_service_rule WHERE is_active").fetchone()["n"] == 11
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_service_type").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_companion_rule WHERE is_active").fetchone()["n"] == 10
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_platform").fetchone()["n"] == 21
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_platform WHERE NOT in_gsim").fetchone()["n"] == 10
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_platform_stack").fetchone()["n"] == 51
    assert conn.execute("SELECT count(*) AS n FROM mapping.gsim_platform_alias").fetchone()["n"] == 13
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_offering_tech_stack").fetchone()["n"] == 31
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_platform_guard").fetchone()["n"] == 18
    rows = conn.execute(
        "SELECT mapping_status::text AS s, link_status, count(*) AS n FROM mapping.scope_item_offering_link GROUP BY 1, 2 ORDER BY 2"
    ).fetchall()
    assert [(r["s"], r["link_status"], r["n"]) for r in rows] == [
        ("PROPOSED", "DELIVERY_SERVICE", 35), ("PROPOSED", "ENABLING", 70), ("PROPOSED", "GAP", 25), ("PROPOSED", "PRODUCTISED", 257)]
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary").fetchone()["n"] == 226
    # 483 links in all: 387 decisions' own (257 primary DELIVERS, 70 enabling, 35 service, 25 gap carry none) + 226 secondary
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE link_type = 'DELIVERS'").fetchone()["n"] + 257 \
        + conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE link_type = 'ENABLES'").fetchone()["n"] == 483
    # rulings: 35 rows wait under four rulings, the rest are FINAL
    rul = {r["ruling_id"]: r["n"] for r in conn.execute(
        "SELECT ruling_id, count(*) AS n FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING' GROUP BY 1").fetchall()}
    assert rul == {"R1-INTEGRATION": 8, "R2-EXPERIENCE-CLOUD": 11, "R3-GTM-SOLD-SERVICE": 5, "R4-GTM-OVERLAP-PRIMARY": 11}
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE decision_status = 'FINAL'").fetchone()["n"] == 352
    # every delivery service names its type; the 35 are what the service rules detect
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE link_status = 'DELIVERY_SERVICE' AND service_type IS NULL").fetchone()["n"] == 0
    r = conn.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()
    assert (r["routing_ok"], r["routing_total"], r["service_ok"], r["service_total"], r["service_false_positives"]) == (257, 257, 35, 35, 0)
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE mapping_status <> 'PROPOSED'").fetchone()["n"] == 0
    # provenance on every row
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE origin <> 'REFERENCE' OR method <> 'REFERENCE' OR mapping_version <> 'MAP-2026-10-06-v5.2'"
    ).fetchone()["n"] == 0
    # the catalogue's own offering projection is untouched (validation.sql line 14)
    assert conn.execute("SELECT count(*) AS n FROM offref.productised_offering").fetchone()["n"] == 13
    # and nothing is effective while nothing is approved
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_scope_item_offering_link").fetchone()["n"] == 0


def test_ac_b01_the_eight_offerings_carry_the_gtm_names(conn):
    names = {r["offering_name"] for r in conn.execute("SELECT offering_name FROM offref.gtm_offering").fetchall()}
    assert names == {
        "Financial Services Customer Platform", "Personalized Customer Engagement", "Digital Account Opening & Onboarding",
        "Digital Lending Platform", "Contact Center Modernization", "Salesforce Platform Optimization & Governance",
        "Agentic Workforce", "Data Modernization"}
    # each crosswalks to one Pillar-1 canonical catalogue code of the current release
    rows = conn.execute(
        """SELECT g.gtm_offering_id, g.catalogue_offering_id,
                  EXISTS (SELECT 1 FROM offref.productised_offering p JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
                           WHERE p.offering_id = g.catalogue_offering_id) AS in_catalogue
             FROM offref.gtm_offering g"""
    ).fetchall()
    assert all(r["catalogue_offering_id"] and r["in_catalogue"] for r in rows), rows


def test_ac_b02_identifiers_follow_their_patterns_and_capabilities_belong_to_their_offering(conn):
    for r in conn.execute("SELECT gtm_offering_id FROM offref.gtm_offering").fetchall():
        assert re.fullmatch(r"OFF-[A-Z]+", r["gtm_offering_id"])
    for r in conn.execute("SELECT capability_id, gtm_offering_id, capability_type FROM offref.gtm_offering_capability").fetchall():
        assert re.fullmatch(r"OFF-[A-Z]+\.(C|D)\d{2}", r["capability_id"])
        assert r["capability_id"].startswith(r["gtm_offering_id"] + ".")
        assert (r["capability_type"] == "DATA_PRODUCT") == (r["gtm_offering_id"] == "OFF-DMOD")
    assert conn.execute("SELECT count(*) AS n FROM offref.gtm_offering_capability WHERE gtm_offering_id = 'OFF-DMOD'").fetchone()["n"] == 21


def test_ac_b03_every_published_item_has_exactly_one_decision_in_the_contract_s_shape(conn):
    assert conn.execute(
        """SELECT count(*) AS n FROM gsim.scope_item s
            WHERE s.lifecycle_status = 'PUBLISHED' AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_link l WHERE l.si_id = s.si_id)"""
    ).fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM dq.v_items_without_offering_link").fetchone()["n"] == 0
    # AC-04 as data: the CHECK constraint holds, so the shape rules hold by construction
    bad = conn.execute(
        """SELECT count(*) AS n FROM mapping.scope_item_offering_link
            WHERE (link_status = 'PRODUCTISED' AND (gtm_offering_id IS NULL OR capability_id IS NULL OR gap_cluster_id IS NOT NULL))
               OR (link_status = 'GAP' AND (gap_cluster_id IS NULL OR gtm_offering_id IS NOT NULL OR capability_id IS NOT NULL))
               OR (link_status = 'ENABLING' AND (gtm_offering_id IS NOT NULL OR capability_id IS NOT NULL OR gap_cluster_id IS NOT NULL OR service_type IS NOT NULL))
               OR (link_status = 'DELIVERY_SERVICE' AND (gtm_offering_id IS NOT NULL OR capability_id IS NOT NULL OR gap_cluster_id IS NOT NULL OR service_type IS NULL))
               OR (link_status <> 'DELIVERY_SERVICE' AND service_type IS NOT NULL)"""
    ).fetchone()["n"]
    assert bad == 0
    # AC-05: the capability is of the offering (the composite FK makes this true; checked anyway)
    assert conn.execute(
        """SELECT count(*) AS n FROM mapping.scope_item_offering_link l JOIN offref.gtm_offering_capability c ON c.capability_id = l.capability_id
            WHERE c.gtm_offering_id <> l.gtm_offering_id"""
    ).fetchone()["n"] == 0
    # AC-06: no secondary DELIVERS row on an enabling or gap item; every enabling item enables something;
    # productised Low-confidence rows ≤ 5
    assert conn.execute(
        """SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary x JOIN mapping.scope_item_offering_link l ON l.si_id = x.si_id
            WHERE x.link_type = 'DELIVERS' AND l.link_status <> 'PRODUCTISED'"""
    ).fetchone()["n"] == 0
    assert conn.execute(
        """SELECT count(*) AS n FROM mapping.scope_item_offering_link l
            WHERE l.link_status = 'ENABLING' AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_link_secondary x WHERE x.si_id = l.si_id AND x.link_type = 'ENABLES')"""
    ).fetchone()["n"] == 0
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE link_status = 'PRODUCTISED' AND confidence = 'L'"
    ).fetchone()["n"] <= 5
    # every productised row cites the rule that decided its offering
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE link_status = 'PRODUCTISED' AND rule_id IS NULL"
    ).fetchone()["n"] == 0


def test_the_seeded_decisions_are_the_contract_s_worked_examples(conn):
    rows = {r["si_id"]: r for r in conn.execute(
        """SELECT si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type, confidence, rule_id
             FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s)""",
        (["SI-DC-037", "SI-FSC-013", "SI-FSC-069", "SI-FSC-130", "SI-CHM-001", "SI-DC-050"],)).fetchall()}
    assert (rows["SI-DC-037"]["gtm_offering_id"], rows["SI-DC-037"]["capability_id"], rows["SI-DC-037"]["rule_id"]) == ("OFF-DMOD", "OFF-DMOD.D01", "R06")
    assert (rows["SI-FSC-013"]["gtm_offering_id"], rows["SI-FSC-013"]["capability_id"], rows["SI-FSC-013"]["rule_id"]) == ("OFF-CCM", "OFF-CCM.C02", "R07")
    assert (rows["SI-FSC-069"]["gtm_offering_id"], rows["SI-FSC-069"]["rule_id"]) == ("OFF-FSCP", "R12")
    assert rows["SI-FSC-130"]["link_status"] == "ENABLING" and rows["SI-FSC-130"]["gtm_offering_id"] is None
    assert (rows["SI-CHM-001"]["link_status"], rows["SI-CHM-001"]["service_type"]) == ("DELIVERY_SERVICE", "CHANGE_MANAGEMENT")
    assert (rows["SI-DC-050"]["gtm_offering_id"], rows["SI-DC-050"]["capability_id"]) == ("OFF-DMOD", "OFF-DMOD.D06")


def test_the_loader_is_idempotent_and_never_overwrites_a_decision(conn):
    """The cloud gate job runs the loader on every deploy against a database in
    use (PLAN.md §31.2.3, §32.4). Re-running the same version must insert
    nothing and move nothing — including a decision a person has since
    approved — and write no ledger row, because nothing disagrees."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'APPROVED', reviewed_by = 'person' WHERE si_id = 'SI-DC-037'")
    conn.commit()   # the loader connects on its own; it must see the person's row
    try:
        repo = Path(__file__).resolve().parents[2]
        out = subprocess.run([sys.executable, str(repo / "seed" / "load_offering_map.py")], capture_output=True, text=True,
                             env={**os.environ, "DATABASE_URL": ""}, check=True).stdout
        assert '"decisions_unchanged": 387' in out and '"decisions_inserted"' not in out and '"decisions_replaced_in_place"' not in out, out
        assert '"reference_changes_pending_items": []' in out
        row = conn.execute("SELECT mapping_status::text AS s, reviewed_by FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-037'").fetchone()
        assert row == {"s": "APPROVED", "reviewed_by": "person"}
    finally:
        conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE si_id = 'SI-DC-037'")
        conn.commit()
