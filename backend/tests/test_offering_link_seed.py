"""AC-N01..AC-N03 — the reference set as seeded into schema offering (contract AC-01..AC-06, v5.5).

A fresh `make db-gate` loads the v5.5 package: eight productised offerings and
Data Modernization's twenty-one data-product offerings, fifty capabilities
(49 + OFF-DMOD.C01), six gap clusters, twenty routing rules, eleven service
rules, eight service types, the platform registry (21 platforms, 51 stack
rows, 13 aliases → 31 derived pairs), ten companion rules, and one decision
per Scope Item with its links — every decision PROPOSED. Nothing outside
schema offering is written. These tests read the seeded database; nothing
here approves anything.
"""
import re

VERSION = "MAP-2026-10-06-v5.5"


def test_ac_n01_counts_and_states(conn):
    assert conn.execute("SELECT count(*) AS n FROM offering.offering WHERE offering_level = 'OFFERING'").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM offering.offering WHERE offering_level = 'DATA_PRODUCT_OFFERING'").fetchone()["n"] == 21
    assert conn.execute("SELECT count(*) AS n FROM offering.offering WHERE parent_offering_id = 'OFF-DMOD'").fetchone()["n"] == 21
    assert conn.execute("SELECT count(*) AS n FROM offering.offering_capability").fetchone()["n"] == 50
    assert conn.execute("SELECT count(*) AS n FROM offering.offering_capability WHERE offering_id = 'OFF-DMOD'").fetchone()["n"] == 1
    assert conn.execute("SELECT count(*) AS n FROM offering.v_target").fetchone()["n"] == 70
    assert conn.execute("SELECT count(*) AS n FROM offering.offering_catalogue_crosswalk").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM offering.data_product_draft_crosswalk").fetchone()["n"] == 21
    assert conn.execute("SELECT count(*) AS n FROM offering.gap_cluster WHERE is_active").fetchone()["n"] == 6
    assert conn.execute("SELECT count(*) AS n FROM offering.routing_rule WHERE is_active").fetchone()["n"] == 20
    assert conn.execute("SELECT count(*) AS n FROM offering.service_rule WHERE is_active").fetchone()["n"] == 11
    assert conn.execute("SELECT count(*) AS n FROM offering.service_type").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM offering.companion_rule WHERE active").fetchone()["n"] == 10
    assert conn.execute("SELECT count(*) AS n FROM offering.platform_registry").fetchone()["n"] == 21
    assert conn.execute("SELECT count(*) AS n FROM offering.platform_registry WHERE NOT in_gsim").fetchone()["n"] == 10
    assert conn.execute("SELECT count(*) AS n FROM offering.offering_platform_stack").fetchone()["n"] == 51
    assert conn.execute("SELECT count(*) AS n FROM offering.platform_alias").fetchone()["n"] == 13
    assert conn.execute("SELECT count(*) AS n FROM offering.offering_tech_stack").fetchone()["n"] == 31
    assert conn.execute("SELECT count(*) AS n FROM offering.v_platform_guard").fetchone()["n"] == 18
    rows = conn.execute("SELECT mapping_status AS s, status, count(*) AS n FROM offering.scope_item_mapping GROUP BY 1, 2 ORDER BY 2").fetchall()
    assert [(r["s"], r["status"], r["n"]) for r in rows] == [
        ("PROPOSED", "DELIVERY_SERVICE", 35), ("PROPOSED", "ENABLING", 70), ("PROPOSED", "GAP", 25), ("PROPOSED", "PRODUCTISED", 257)]
    # 483 links in all: 257 primary DELIVERS (one per productised decision) + 226 others (70 DELIVERS, 156 ENABLES)
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link").fetchone()["n"] == 483
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE is_primary").fetchone()["n"] == 257
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE NOT is_primary AND link_type = 'DELIVERS'").fetchone()["n"] == 70
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE link_type = 'ENABLES'").fetchone()["n"] == 156
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE is_primary AND link_type <> 'DELIVERS'").fetchone()["n"] == 0
    # Data Modernization: 45 decisions, every one naming its data product under the one capability
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE offering_id = 'OFF-DMOD'").fetchone()["n"] == 45
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE offering_id = 'OFF-DMOD' AND (sub_offering_id IS NULL OR capability_id <> 'OFF-DMOD.C01')").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE offering_id <> 'OFF-DMOD' AND sub_offering_id IS NOT NULL").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE (offering_id = 'OFF-DMOD' AND link_type = 'DELIVERS') <> (sub_offering_id IS NOT NULL)").fetchone()["n"] == 0
    # rulings: 35 rows wait under four rulings, the rest are FINAL
    rul = {r["ruling_id"]: r["n"] for r in conn.execute(
        "SELECT ruling_id, count(*) AS n FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING' GROUP BY 1").fetchall()}
    assert rul == {"R1-INTEGRATION": 8, "R2-EXPERIENCE-CLOUD": 11, "R3-GTM-SOLD-SERVICE": 5, "R4-GTM-OVERLAP-PRIMARY": 11}
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE decision_status = 'FINAL'").fetchone()["n"] == 352
    # every delivery service names its type; the 35 are what the service rules detect
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE status = 'DELIVERY_SERVICE' AND service_type IS NULL").fetchone()["n"] == 0
    r = conn.execute("SELECT * FROM offering.rules_reproduce_reference()").fetchone()
    assert (r["routing_ok"], r["routing_total"], r["service_ok"], r["service_total"], r["service_false_positives"]) == (257, 257, 35, 35, 0)
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE mapping_status <> 'PROPOSED'").fetchone()["n"] == 0
    # provenance on every row
    assert conn.execute(
        "SELECT count(*) AS n FROM offering.scope_item_mapping WHERE origin <> 'REFERENCE' OR method <> 'REFERENCE' OR mapping_version <> %s", (VERSION,)
    ).fetchone()["n"] == 0
    # the two integrity views are empty; before anything is approved NOTHING is estimable (0022: an APPROVED
    # DELIVERS link is what makes a target estimable) — 49 capabilities outside Data Modernization and 21 data products
    assert conn.execute("SELECT count(*) AS n FROM offering.v_relationship_violations").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.v_mapping_link_mismatch").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.v_integrity_violations").fetchone()["n"] == 0
    ne = {r["target_type"]: r["n"] for r in conn.execute("SELECT target_type, count(*) AS n FROM offering.v_not_estimable GROUP BY 1").fetchall()}
    assert ne == {"CAPABILITY": 49, "DATA_PRODUCT_OFFERING": 21}
    # the two lists for delivery services differ where the reference says they do (12 + 4), and nothing aligns them by code
    dis = conn.execute("SELECT count(*) FILTER (WHERE offering_side_delivery_service) AS o, count(*) FILTER (WHERE capability_side_service_activity) AS c FROM offering.v_delivery_service_disagreement").fetchone()
    assert (dis["o"], dis["c"]) == (12, 4)
    # the catalogue's own offering projection and the capability side are untouched (validation.sql)
    assert conn.execute("SELECT count(*) AS n FROM offref.productised_offering").fetchone()["n"] == 13
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_classification WHERE classification = 'SERVICE_ACTIVITY'").fetchone()["n"] == 27
    # and nothing is effective while nothing is approved
    assert conn.execute("SELECT count(*) AS n FROM offering.v_membership").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.v_rail").fetchone()["n"] == 0


def test_ac_n01_the_eight_offerings_carry_the_gtm_names_and_crosswalk_to_the_catalogue(conn):
    names = {r["offering_name"] for r in conn.execute("SELECT offering_name FROM offering.offering WHERE offering_level = 'OFFERING'").fetchall()}
    assert names == {
        "Financial Services Customer Platform", "Personalized Customer Engagement", "Digital Account Opening & Onboarding",
        "Digital Lending Platform", "Contact Center Modernization", "Salesforce Platform Optimization & Governance",
        "Agentic Workforce", "Data Modernization"}
    rows = conn.execute(
        """SELECT x.offering_id, x.catalogue_offering_id,
                  EXISTS (SELECT 1 FROM offref.productised_offering p JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
                           WHERE p.offering_id = x.catalogue_offering_id) AS in_catalogue
             FROM offering.offering_catalogue_crosswalk x"""
    ).fetchall()
    assert len(rows) == 8 and all(r["catalogue_offering_id"] and r["in_catalogue"] for r in rows), rows
    # never by name: Campaign Performance Analytics is a PCE capability AND a Data Modernization data product
    assert conn.execute("SELECT capability_id FROM offering.offering_capability WHERE capability_name = 'Campaign Performance Analytics'").fetchone()["capability_id"] == "OFF-PCE.C05"
    assert conn.execute("SELECT offering_id FROM offering.offering WHERE offering_name = 'Campaign Performance Analytics'").fetchone()["offering_id"] == "OFF-DMOD-D08"


def test_ac_n02_identifiers_follow_their_patterns_and_targets_belong_to_their_offering(conn):
    for r in conn.execute("SELECT offering_id, offering_level, parent_offering_id FROM offering.offering").fetchall():
        if r["offering_level"] == "OFFERING":
            assert re.fullmatch(r"OFF-[A-Z]+", r["offering_id"]) and r["parent_offering_id"] is None
        else:
            assert re.fullmatch(r"OFF-DMOD-D\d{2}", r["offering_id"]) and r["parent_offering_id"] == "OFF-DMOD"
    for r in conn.execute("SELECT capability_id, offering_id FROM offering.offering_capability").fetchall():
        assert re.fullmatch(r"OFF-[A-Z]+\.C\d{2}", r["capability_id"])
        assert r["capability_id"].startswith(r["offering_id"] + ".")
    # the v5.2 shape (OFF-DMOD.Dnn) exists nowhere any more
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE capability_id ~ '^OFF-DMOD\\.D'").fetchone()["n"] == 0
    for r in conn.execute("SELECT target_id, target_type, offering_id, sub_offering_id, capability_id FROM offering.v_target").fetchall():
        if r["target_type"] == "CAPABILITY":
            assert r["sub_offering_id"] is None and r["capability_id"] == r["target_id"] and r["offering_id"] != "OFF-DMOD"
        else:
            assert (r["offering_id"], r["capability_id"], r["sub_offering_id"]) == ("OFF-DMOD", "OFF-DMOD.C01", r["target_id"])


def test_ac_n03_every_published_item_has_exactly_one_decision_in_the_contract_s_shape(conn):
    assert conn.execute(
        """SELECT count(*) AS n FROM gsim.scope_item s
            WHERE s.lifecycle_status = 'PUBLISHED' AND NOT EXISTS (SELECT 1 FROM offering.scope_item_mapping m WHERE m.si_id = s.si_id)"""
    ).fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.v_dq_items_without_decision").fetchone()["n"] == 0
    # the CHECK constraints hold, so the shape rules hold by construction; checked as data anyway
    bad = conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_mapping
            WHERE (status = 'PRODUCTISED' AND (offering_id IS NULL OR capability_id IS NULL OR gap_cluster_id IS NOT NULL))
               OR (status = 'GAP' AND (gap_cluster_id IS NULL OR offering_id IS NOT NULL OR capability_id IS NOT NULL))
               OR (status = 'ENABLING' AND (offering_id IS NOT NULL OR capability_id IS NOT NULL OR gap_cluster_id IS NOT NULL OR service_type IS NOT NULL))
               OR (status = 'DELIVERY_SERVICE' AND (offering_id IS NOT NULL OR capability_id IS NOT NULL OR gap_cluster_id IS NOT NULL OR service_type IS NULL))
               OR (status <> 'DELIVERY_SERVICE' AND service_type IS NOT NULL)"""
    ).fetchone()["n"]
    assert bad == 0
    # R3: the capability is of the offering (the composite FK makes this true; checked anyway)
    assert conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_link l JOIN offering.offering_capability c ON c.capability_id = l.capability_id
            WHERE c.offering_id <> l.offering_id"""
    ).fetchone()["n"] == 0
    # R2: a data product is under its row's offering
    assert conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_link l JOIN offering.offering d ON d.offering_id = l.sub_offering_id
            WHERE d.parent_offering_id <> l.offering_id OR d.offering_level <> 'DATA_PRODUCT_OFFERING'"""
    ).fetchone()["n"] == 0
    # no DELIVERS row on an enabling, gap or service item; every enabling item enables something;
    # productised Low-confidence rows ≤ 5
    assert conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_link x JOIN offering.scope_item_mapping m ON m.si_id = x.si_id
            WHERE x.link_type = 'DELIVERS' AND m.status <> 'PRODUCTISED'"""
    ).fetchone()["n"] == 0
    assert conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_mapping m
            WHERE m.status = 'ENABLING' AND NOT EXISTS (SELECT 1 FROM offering.scope_item_link x WHERE x.si_id = m.si_id AND x.link_type = 'ENABLES')"""
    ).fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE status = 'PRODUCTISED' AND confidence = 'L'").fetchone()["n"] <= 5
    # every productised row cites the rule that decided its offering
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping WHERE status = 'PRODUCTISED' AND rule_id IS NULL").fetchone()["n"] == 0
    # the primary row mirrors its decision: written through by the database, never by the loader
    assert conn.execute(
        """SELECT count(*) AS n FROM offering.scope_item_mapping m JOIN offering.scope_item_link l ON l.si_id = m.si_id AND l.is_primary
            WHERE l.offering_id <> m.offering_id OR l.sub_offering_id IS NOT DISTINCT FROM NULL AND m.sub_offering_id IS NOT NULL
               OR l.capability_id <> m.capability_id OR l.confidence <> m.confidence OR l.mapping_status <> m.mapping_status"""
    ).fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE is_primary AND rationale <> 'the decision''s primary link'").fetchone()["n"] == 0


def test_the_seeded_decisions_are_the_contract_s_worked_examples(conn):
    rows = {r["si_id"]: r for r in conn.execute(
        """SELECT si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, rule_id
             FROM offering.scope_item_mapping WHERE si_id = ANY(%s)""",
        (["SI-DC-037", "SI-FSC-013", "SI-FSC-069", "SI-FSC-130", "SI-CHM-001", "SI-DC-050"],)).fetchall()}
    assert (rows["SI-DC-037"]["offering_id"], rows["SI-DC-037"]["sub_offering_id"], rows["SI-DC-037"]["capability_id"], rows["SI-DC-037"]["rule_id"]) \
        == ("OFF-DMOD", "OFF-DMOD-D01", "OFF-DMOD.C01", "R06")
    assert (rows["SI-FSC-013"]["offering_id"], rows["SI-FSC-013"]["capability_id"], rows["SI-FSC-013"]["rule_id"]) == ("OFF-CCM", "OFF-CCM.C02", "R07")
    assert (rows["SI-FSC-069"]["offering_id"], rows["SI-FSC-069"]["rule_id"]) == ("OFF-FSCP", "R12")
    assert rows["SI-FSC-130"]["status"] == "ENABLING" and rows["SI-FSC-130"]["offering_id"] is None
    assert (rows["SI-CHM-001"]["status"], rows["SI-CHM-001"]["service_type"]) == ("DELIVERY_SERVICE", "CHANGE_MANAGEMENT")
    assert (rows["SI-DC-050"]["offering_id"], rows["SI-DC-050"]["sub_offering_id"]) == ("OFF-DMOD", "OFF-DMOD-D06")
    # the trace for SI-DC-027 (AC-N10): offering, data product and capability apart, the catalogue offering at the end
    trace = conn.execute("SELECT * FROM offering.v_scope_item_offering_trace WHERE si_id = 'SI-DC-027' AND is_primary").fetchone()
    assert (trace["offering_id"], trace["data_product_offering_id"], trace["capability_id"], trace["catalogue_offering_id"]) == \
        ("OFF-DMOD", "OFF-DMOD-D20", "OFF-DMOD.C01", "OFF-DATA-MOD")
    assert trace["data_product_offering_name"] == "Data Platform Foundation and Setup" and trace["capability_name"] == "Data Modernization"


def test_the_loader_is_idempotent_and_never_overwrites_a_decision(conn):
    """The cloud gate job runs the loader on every deploy against a database in
    use (PLAN.md §31.2.3, §32.4, §33.6). Re-running the same version must insert
    nothing and move nothing — including a decision a person has since
    approved — and write no ledger row, because nothing disagrees."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'APPROVED', reviewed_by = 'person' WHERE si_id = 'SI-DC-037'")
    conn.commit()   # the loader connects on its own; it must see the person's row
    try:
        repo = Path(__file__).resolve().parents[2]
        run = subprocess.run([sys.executable, str(repo / "seed" / "load_offering_map.py")], capture_output=True, text=True,
                             env={**os.environ, "DATABASE_URL": ""})
        assert run.returncode == 0, run.stderr[-2000:]   # the loader's own words, not a bare exit status
        out = run.stdout
        assert '"decisions_unchanged": 387' in out and '"decisions_inserted"' not in out and '"decisions_replaced_in_place"' not in out, out
        assert '"reference_changes_pending_items": []' in out and '"integrity_views_empty": true' in out
        row = conn.execute("SELECT mapping_status AS s, reviewed_by FROM offering.scope_item_mapping WHERE si_id = 'SI-DC-037'").fetchone()
        assert row == {"s": "APPROVED", "reviewed_by": "person"}
        # the primary link followed the person's approval by trigger and the loader left it so
        assert conn.execute("SELECT mapping_status FROM offering.scope_item_link WHERE si_id = 'SI-DC-037' AND is_primary").fetchone()["mapping_status"] == "APPROVED"
    finally:
        conn.execute("UPDATE offering.scope_item_mapping SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE si_id = 'SI-DC-037'")
        conn.commit()
