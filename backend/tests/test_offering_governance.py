"""AC-M04, AC-M05, AC-M06, AC-M08, AC-M10, AC-M12 — the v5.2 review queues beyond the decision
(PLAN.md §32.4, §32.5): the four rulings, the auto-approved queue's revert, the
sync ledger, companion proposals, not estimable, the rules and the registry.
"""
import psycopg
import pytest

from conftest import TESTER, grant, make_estimate

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}
R1 = ["SI-FSC-038", "SI-MS-001", "SI-MS-002", "SI-MS-006", "SI-MS-007", "SI-MS-008", "SI-MS-009", "SI-MS-010"]
R3 = ["SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003", "SI-MS-018"]
R4 = ["SI-AGF-002", "SI-AGF-015", "SI-DC-006", "SI-DC-008", "SI-DC-051", "SI-DC-052", "SI-DC-053", "SI-MS-023", "SI-MS-024", "SI-MS-025", "SI-MS-026"]


def _reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def _pending(conn, ruling_id):
    return [r["si_id"] for r in conn.execute(
        "SELECT si_id FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING' AND ruling_id = %s ORDER BY 1", (ruling_id,)).fetchall()]


def _capability_side(conn) -> list[tuple]:
    return [tuple(r.values()) for r in conn.execute(
        "SELECT si_id, domain::text, classification, mapping_status::text FROM mapping.scope_item_classification ORDER BY si_id, domain").fetchall()]


# ---------------- the rulings card ----------------

def test_the_four_rulings_are_listed_with_the_workbook_s_questions_and_their_rows(client, conn):
    reviewer = _reviewer(conn)
    body = client.get("/api/offering-review/rulings", headers=reviewer).json()
    assert body["pending_rulings"] == 4 and body["pending_rows"] == 35
    by = {r["ruling_id"]: r for r in body["rulings"]}
    assert {k: v["pending"] for k, v in by.items()} == {"R1-INTEGRATION": 8, "R2-EXPERIENCE-CLOUD": 11, "R3-GTM-SOLD-SERVICE": 5, "R4-GTM-OVERLAP-PRIMARY": 11}
    assert by["R4-GTM-OVERLAP-PRIMARY"]["question"].startswith("Both offerings stay linked. Which is PRIMARY")
    assert set(by["R3-GTM-SOLD-SERVICE"]["options"]) == {"KEEP", "RECLASSIFY"}
    assert [r["si_id"] for r in by["R3-GTM-SOLD-SERVICE"]["rows"]] == R3
    # the worklist can show them too, and the Overview counts them
    page = client.get("/api/offering-review/items", headers=reviewer, params={"state": "PENDING_RULING"}).json()
    assert page["total"] == 35 and page["counts"]["pending_ruling"] == 35
    assert client.get("/api/offering-review/items", headers=reviewer, params={"state": "NOPE"}).status_code == 422


def test_ac_m05_keep_changes_no_decision_and_makes_the_rows_final(client, conn):
    reviewer = _reviewer(conn)
    before = {r["si_id"]: (r["link_status"], r["gtm_offering_id"], r["capability_id"]) for r in conn.execute(
        "SELECT si_id, link_status, gtm_offering_id, capability_id FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s)", (R1,)).fetchall()}
    r = client.post("/api/offering-review/rulings/R1-INTEGRATION", headers=reviewer, json={"decision": "KEEP", "note": "GTM wording stands"})
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == 8 and r.json()["kept"] == R1 and r.json()["changed"] == []
    after = {r["si_id"]: (r["link_status"], r["gtm_offering_id"], r["capability_id"]) for r in conn.execute(
        "SELECT si_id, link_status, gtm_offering_id, capability_id FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s)", (R1,)).fetchall()}
    assert after == before
    assert _pending(conn, "R1-INTEGRATION") == [] and _pending(conn, "R2-EXPERIENCE-CLOUD")   # only its own rows
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING'").fetchone()["n"] == 27
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_LINK_RULED' AND detail->>'ruling_id' = 'R1-INTEGRATION'").fetchone()["n"] == 8
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_RULING_APPLIED'").fetchone()["n"] == 1
    # deciding it twice is refused; an unknown option too
    assert client.post("/api/offering-review/rulings/R1-INTEGRATION", headers=reviewer, json={"decision": "KEEP", "note": "again"}).status_code == 409
    assert client.post("/api/offering-review/rulings/R2-EXPERIENCE-CLOUD", headers=reviewer, json={"decision": "SWAP", "note": "x"}).status_code == 422
    assert client.post("/api/offering-review/rulings/R9-NOPE", headers=reviewer, json={"decision": "KEEP", "note": "x"}).status_code == 404
    # and the reference still reproduces: nothing moved
    g = conn.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()
    assert (g["routing_ok"], g["routing_total"], g["service_ok"], g["service_total"], g["service_false_positives"]) == (257, 257, 35, 35, 0)


def test_ac_m05_r1_as_a_gap_moves_the_eight_to_the_integration_cluster_and_retires_their_links(client, conn):
    reviewer = _reviewer(conn)
    r = client.post("/api/offering-review/rulings/R1-INTEGRATION", headers=reviewer, json={"decision": "GAP", "note": "integration platform is not productised"})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == R1
    rows = conn.execute(
        "SELECT si_id, link_status, gap_cluster_id, gtm_offering_id, mapping_status::text AS s, origin::text AS o, method, decision_status FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s)", (R1,)).fetchall()
    assert all((x["link_status"], x["gap_cluster_id"], x["gtm_offering_id"], x["s"], x["o"], x["method"], x["decision_status"]) == ("GAP", "GC-INT", None, "APPROVED", "USER", "SME", "FINAL") for x in rows)
    live = conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE si_id = ANY(%s) AND mapping_status <> 'REJECTED'", (R1,)).fetchone()["n"]
    assert live == 0
    kept = conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE si_id = ANY(%s)", (R1,)).fetchone()["n"]
    assert kept > 0   # rejected, never deleted
    # the ruled rows are a person's now, so the reference gate counts them out: 249 of 249
    g = conn.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()
    assert (g["routing_ok"], g["routing_total"]) == (249, 249)
    # a retired cluster cannot be chosen
    conn.execute("RESET ROLE")
    conn.execute("UPDATE mapping.offering_gap_cluster SET is_active = false WHERE gap_cluster_id = 'GC-WLTH'")
    conn.execute("SET ROLE estimator_app")
    r = client.post("/api/offering-review/rulings/R2-EXPERIENCE-CLOUD", headers=reviewer, json={"decision": "GAP", "note": "x", "gap_cluster_id": "GC-WLTH"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "GAP_CLUSTER_RETIRED"
    r = client.post("/api/offering-review/rulings/R2-EXPERIENCE-CLOUD", headers=reviewer, json={"decision": "GAP", "note": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "GAP_CLUSTER_REQUIRED"


def test_ac_m05_r2_as_enabling_makes_the_portal_builds_set_up_work_for_dao(client, conn):
    reviewer = _reviewer(conn)
    r = client.post("/api/offering-review/rulings/R2-EXPERIENCE-CLOUD", headers=reviewer, json={"decision": "ENABLING", "note": "generic site build is set-up"})
    assert r.status_code == 200, r.text
    assert len(r.json()["changed"]) == 11
    rows = conn.execute(
        "SELECT l.si_id, l.link_status, l.gtm_offering_id, (SELECT array_agg(x.gtm_offering_id) FROM mapping.scope_item_offering_link_secondary x WHERE x.si_id = l.si_id AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED') AS enables"
        " FROM mapping.scope_item_offering_link l WHERE l.ruling_id = 'R2-EXPERIENCE-CLOUD'").fetchall()
    assert all(x["link_status"] == "ENABLING" and x["gtm_offering_id"] is None and x["enables"] == ["OFF-DAO"] for x in rows)
    body = client.get("/api/scope-items/SI-EXP-001/offerings", headers=TESTER).json()
    assert body["builds"] == [] and [e["offering_id"] for e in body["enables"]] == ["OFF-DAO"]
    assert body["decision"]["label"] == "Enabling · set-up for Digital Account Opening & Onboarding"


def test_ac_m05_r3_keep_rejects_the_four_service_classifications_and_touches_nothing_else(client, conn):
    reviewer = _reviewer(conn)
    before = _capability_side(conn)
    r = client.post("/api/offering-review/rulings/R3-GTM-SOLD-SERVICE", headers=reviewer, json={"decision": "KEEP", "note": "the GTM sells these"})
    assert r.status_code == 200, r.text
    assert r.json()["kept"] == R3 and r.json()["changed"] == []
    assert sorted(c["si_id"] for c in r.json()["classification_changes"]) == ["SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003"]
    after = _capability_side(conn)
    changed = {a for a in set(before) ^ set(after)}
    assert {c[0] for c in changed} == {"SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003"}
    assert all(c[3] == "REJECTED" for c in set(after) - set(before))
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_classification WHERE si_id = 'SI-MS-018'").fetchone()["n"] == 0
    # the decisions themselves did not move
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s) AND link_status = 'PRODUCTISED' AND decision_status = 'FINAL'", (R3,)).fetchone()["n"] == 5


def test_ac_m05_r3_reclassify_makes_them_delivery_services_with_their_types(client, conn):
    reviewer = _reviewer(conn)
    r = client.post("/api/offering-review/rulings/R3-GTM-SOLD-SERVICE", headers=reviewer, json={"decision": "RECLASSIFY", "note": "engagement work", "service_type": "NOPE"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_SERVICE_TYPE"
    r = client.post("/api/offering-review/rulings/R3-GTM-SOLD-SERVICE", headers=reviewer, json={"decision": "RECLASSIFY", "note": "engagement work", "service_type": "ADVISORY"})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == R3
    rows = conn.execute("SELECT si_id, link_status, service_type, gtm_offering_id, capability_id FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s) ORDER BY 1", (R3,)).fetchall()
    assert all(x["link_status"] == "DELIVERY_SERVICE" and x["service_type"] and x["gtm_offering_id"] is None and x["capability_id"] is None for x in rows)
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_link_secondary WHERE si_id = ANY(%s) AND mapping_status <> 'REJECTED'", (R3,)).fetchone()["n"] == 0
    # the four classifications stay; MS-018 gains a PROPOSED one
    kept = conn.execute("SELECT count(*) AS n FROM mapping.scope_item_classification WHERE si_id = ANY(%s) AND classification = 'SERVICE_ACTIVITY' AND mapping_status <> 'REJECTED'", (R3,)).fetchone()["n"]
    assert kept == 5
    ms = conn.execute("SELECT mapping_status::text AS s, origin::text AS o FROM mapping.scope_item_classification WHERE si_id = 'SI-MS-018' AND domain = 'CAPABILITY'").fetchone()
    assert ms == {"s": "PROPOSED", "o": "USER"}
    assert [c["si_id"] for c in r.json()["classification_changes"]] == ["SI-MS-018"]


def test_ac_m05_r4_swap_makes_the_alternative_primary_and_keeps_both_links(client, conn, approved):
    """SWAP where the platform guard allows the alternative as a PRIMARY offering
    (the Data Cloud rows: DMOD is allowed for Data Cloud); the Agentforce and
    MuleSoft rows are kept — DMOD/CCM may be a secondary link on those
    Platforms (the stack) but not a primary offering (the guard) — and the
    answer says so for each. Membership is unchanged either way."""
    reviewer = _reviewer(conn)
    before = {x["si_id"]: x for x in conn.execute(
        "SELECT si_id, gtm_offering_id, capability_id FROM mapping.scope_item_offering_link WHERE si_id = ANY(%s)", (R4,)).fetchall()}
    members_before = {x["si_id"]: set(x["o"]) for x in conn.execute(
        "SELECT si_id, array_agg(DISTINCT gtm_offering_id) AS o FROM mapping.v_scope_item_offering_membership WHERE si_id = ANY(%s) AND link_type = 'DELIVERS' GROUP BY 1", (R4,)).fetchall()}
    r = client.post("/api/offering-review/rulings/R4-GTM-OVERLAP-PRIMARY", headers=reviewer, json={"decision": "SWAP", "note": "the data offering leads"})
    assert r.status_code == 200, r.text
    swapped = ["SI-DC-006", "SI-DC-008", "SI-DC-051", "SI-DC-052", "SI-DC-053"]
    assert r.json()["changed"] == swapped
    assert sorted(k["si_id"] for k in r.json()["kept_by_guard"]) == sorted(set(R4) - set(swapped))
    assert all("not allowed as a primary offering" in k["why"] for k in r.json()["kept_by_guard"])
    assert _pending(conn, "R4-GTM-OVERLAP-PRIMARY") == []
    for si in swapped:
        now = conn.execute("SELECT gtm_offering_id, capability_id, override_reason, rule_id, decision_status, mapping_status::text AS s FROM mapping.scope_item_offering_link WHERE si_id = %s", (si,)).fetchone()
        assert now["gtm_offering_id"] == "OFF-DMOD" and now["gtm_offering_id"] != before[si]["gtm_offering_id"], si
        assert now["decision_status"] == "FINAL" and now["s"] == "APPROVED"
        assert now["override_reason"].startswith("ruling R4-GTM-OVERLAP-PRIMARY") and now["rule_id"]   # the trigger kept the rule that would have decided
        sec = conn.execute("SELECT gtm_offering_id, capability_id FROM mapping.scope_item_offering_link_secondary WHERE si_id = %s AND link_type = 'DELIVERS' AND mapping_status <> 'REJECTED'", (si,)).fetchall()
        assert (before[si]["gtm_offering_id"], before[si]["capability_id"]) in {(x["gtm_offering_id"], x["capability_id"]) for x in sec}, si
    for si in R4:
        members = {x["gtm_offering_id"] for x in conn.execute("SELECT DISTINCT gtm_offering_id FROM mapping.v_scope_item_offering_membership WHERE si_id = %s AND link_type = 'DELIVERS'", (si,)).fetchall()}
        assert members == members_before[si], si     # membership unchanged
    kept = conn.execute("SELECT gtm_offering_id FROM mapping.scope_item_offering_link WHERE si_id = 'SI-AGF-002'").fetchone()
    assert kept["gtm_offering_id"] == "OFF-AGW"
    # the rail still lists SI-DC-006 under both offerings; its card's primary moved
    assert "SI-DC-006" in client.get("/api/offerings/OFF-PCE/scope-items", headers=TESTER).json()["si_ids"]
    assert "SI-DC-006" in client.get("/api/offerings/OFF-DMOD/scope-items", headers=TESTER).json()["si_ids"]
    card = client.get("/api/scope-items/SI-DC-006", headers=TESTER).json()
    assert card["primary_offering_id"] == "OFF-DMOD" and set(card["offering_ids"]) == {"OFF-DMOD", "OFF-PCE"}
    # the rulings card says R4 is decided
    by = {x["ruling_id"]: x for x in client.get("/api/offering-review/rulings", headers=reviewer).json()["rulings"]}
    assert by["R4-GTM-OVERLAP-PRIMARY"]["decided"] is True and by["R4-GTM-OVERLAP-PRIMARY"]["decision"] == "SWAP"


def test_a_ruling_re_resolves_editable_lines_and_leaves_frozen_ones(client, conn, writer, approved):
    reviewer = _reviewer(conn)
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-038"})     # R1 row: FSCP.C04, off-header
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["offering_resolution"]["method"] == "OFF_HEADER_CAPABILITY"
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]   # rev is frozen now
    r = client.post("/api/offering-review/rulings/R1-INTEGRATION", headers=reviewer, json={"decision": "GAP", "note": "gap"})
    assert r.status_code == 200, r.text
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    live = client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"][0]
    assert frozen["offering_resolution"]["method"] == "OFF_HEADER_CAPABILITY"
    assert live["offering_resolution"]["method"] == "NOT_PRODUCTISED" and live["offering_resolution"]["gap_cluster_id"] == "GC-INT"


# ---------------- the auto-approved queue: revert ----------------

def test_ac_m12_an_automatic_decision_can_be_reverted_with_a_note(client, conn, approved):
    reviewer = _reviewer(conn)
    conn.execute("UPDATE mapping.scope_item_offering_link SET origin = 'AUTOLINK', method = 'AUTO_LINK', reviewed_by = 'autolink' WHERE si_id = 'SI-DC-037'")
    assert "SI-DC-037" in client.get("/api/offerings/OFF-DMOD/scope-items", headers=TESTER).json()["si_ids"]
    r = client.post("/api/offering-review/items/SI-DC-037/revert", headers=reviewer, json={"note": "household roll-up is a data product, not golden record"})
    assert r.status_code == 200 and r.json()["mapping_status"] == "PROPOSED"
    row = conn.execute("SELECT mapping_status::text AS s, reviewed_by, rationale FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-037'").fetchone()
    assert row["s"] == "PROPOSED" and row["reviewed_by"] is None and "reverted by" in row["rationale"]
    assert "SI-DC-037" not in client.get("/api/offerings/OFF-DMOD/scope-items", headers=TESTER).json()["si_ids"]
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_LINK_REVERT' AND entity_id = 'SI-DC-037'").fetchone()["n"] == 1
    # a person's own decision cannot be reverted this way
    assert client.post("/api/offering-review/items/SI-DC-038/revert", headers=reviewer, json={"note": "x"}).status_code == 409
    assert client.post("/api/offering-review/items/SI-DC-037/revert", headers=reviewer, json={}).status_code == 422


# ---------------- the sync ledger ----------------

def _ledger_row(conn, si_id="SI-DC-037"):
    return conn.execute(
        """INSERT INTO mapping.offering_link_reference_change (si_id, source_version, field_changes, previous, proposed)
           VALUES (%s, 'MAP-TEST-v9', ARRAY['capability_id'],
                   '{"link_status": "PRODUCTISED", "gtm_offering_id": "OFF-DMOD", "capability_id": "OFF-DMOD.D01"}'::jsonb,
                   '{"link_status": "PRODUCTISED", "gtm_offering_id": "OFF-DMOD", "capability_id": "OFF-DMOD.D06", "gap_cluster_id": null,
                     "service_type": null, "confidence": "H", "rationale": "v9 moved it to segmentation", "decision_status": "FINAL", "ruling_id": null}'::jsonb)
           RETURNING change_id""", (si_id,)).fetchone()["change_id"]


def test_ac_m04_applying_a_reference_change_writes_audits_and_re_resolves_editable_lines_only(client, conn, writer, approved):
    reviewer = _reviewer(conn)
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    cid = _ledger_row(conn)
    listed = client.get("/api/offering-review/reference-changes", headers=reviewer).json()
    assert listed["pending"] == 1 and listed["changes"][0]["field_changes"] == ["capability_id"]
    r = client.post(f"/api/offering-review/reference-changes/{cid}/apply", headers=reviewer, json={"note": "agreed"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "APPLIED" and r.json()["lines_re_resolved"] == 1
    row = conn.execute("SELECT capability_id, method, origin::text AS o, mapping_status::text AS s, reviewed_by FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-037'").fetchone()
    assert (row["capability_id"], row["method"], row["o"], row["s"], row["reviewed_by"]) == ("OFF-DMOD.D06", "SME", "USER", "APPROVED", REVIEWER["X-Dev-User"])
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["offering_resolution"]["capability_id"]
    live = client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"][0]["offering_resolution"]["capability_id"]
    assert (frozen, live) == ("OFF-DMOD.D01", "OFF-DMOD.D06")
    assert conn.execute("SELECT status, decided_by FROM mapping.offering_link_reference_change WHERE change_id = %s", (cid,)).fetchone() == {"status": "APPLIED", "decided_by": REVIEWER["X-Dev-User"]}
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_LINK_REFERENCE_APPLIED' AND entity_id = 'SI-DC-037'").fetchone()["n"] == 1
    assert client.post(f"/api/offering-review/reference-changes/{cid}/apply", headers=reviewer, json={}).status_code == 409


def test_ac_m04_declining_records_who_and_why_and_the_decision_stands(client, conn, approved):
    reviewer = _reviewer(conn)
    cid = _ledger_row(conn)
    assert client.post(f"/api/offering-review/reference-changes/{cid}/decline", headers=reviewer, json={}).status_code == 422
    r = client.post(f"/api/offering-review/reference-changes/{cid}/decline", headers=reviewer, json={"note": "D01 is right for this item"})
    assert r.status_code == 200 and r.json()["status"] == "DECLINED"
    row = conn.execute("SELECT status, decided_by, note FROM mapping.offering_link_reference_change WHERE change_id = %s", (cid,)).fetchone()
    assert row == {"status": "DECLINED", "decided_by": REVIEWER["X-Dev-User"], "note": "D01 is right for this item"}
    assert conn.execute("SELECT capability_id FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-037'").fetchone()["capability_id"] == "OFF-DMOD.D01"
    assert client.get("/api/offering-review/reference-changes", headers=reviewer, params={"status": "DECLINED"}).json()["changes"][0]["change_id"] == cid
    # the ledger cannot be unwritten by the application role
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with conn.transaction():
            conn.execute("DELETE FROM mapping.offering_link_reference_change WHERE change_id = %s", (cid,))


def test_the_loader_s_sync_proposes_a_ledger_row_against_a_person_s_decision_and_replaces_an_untouched_one(conn):
    """AC-M03's shape on the current reference: a person approves one row and
    changes another; a re-run of the SAME version writes nothing (nothing
    disagrees); a disagreeing reference row against the person's decision
    becomes one PENDING ledger row and the decision stands."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'APPROVED', reviewed_by = 'person', reviewed_at = now() WHERE si_id = 'SI-DC-037'")
    conn.execute("UPDATE mapping.scope_item_offering_link SET capability_id = 'OFF-DMOD.D06', method = 'SME', origin = 'USER', mapping_status = 'APPROVED', reviewed_by = 'person', reviewed_at = now(), rationale = 'SME says segmentation' WHERE si_id = 'SI-DC-038'")
    conn.commit()
    try:
        repo = Path(__file__).resolve().parents[2]
        out = subprocess.run([sys.executable, str(repo / "seed" / "load_offering_map.py")], capture_output=True, text=True,
                             env={**os.environ, "DATABASE_URL": ""}, check=True).stdout
        assert '"reference_changes_pending": 1' in out and '"reference_changes_pending_items": [\n  "SI-DC-038"\n ]' in out, out
        row = conn.execute("SELECT capability_id, mapping_status::text AS s, reviewed_by FROM mapping.scope_item_offering_link WHERE si_id = 'SI-DC-038'").fetchone()
        assert row == {"capability_id": "OFF-DMOD.D06", "s": "APPROVED", "reviewed_by": "person"}
        led = conn.execute("SELECT status, field_changes, proposed->>'capability_id' AS cap FROM mapping.offering_link_reference_change WHERE si_id = 'SI-DC-038'").fetchone()
        assert led["status"] == "PENDING" and led["field_changes"] == ["capability_id"] and led["cap"] == "OFF-DMOD.D01"
        # a second run of the same version supersedes nothing new: still one pending row
        subprocess.run([sys.executable, str(repo / "seed" / "load_offering_map.py")], capture_output=True, text=True, env={**os.environ, "DATABASE_URL": ""}, check=True)
        assert conn.execute("SELECT count(*) AS n FROM mapping.offering_link_reference_change WHERE si_id = 'SI-DC-038' AND status = 'PENDING'").fetchone()["n"] == 1
    finally:
        conn.rollback()
        conn.execute("RESET ROLE")
        conn.execute("DELETE FROM mapping.offering_link_reference_change WHERE si_id = 'SI-DC-038'")
        conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE si_id = 'SI-DC-037'")
        conn.execute("UPDATE mapping.scope_item_offering_link SET capability_id = 'OFF-DMOD.D01', method = 'REFERENCE', origin = 'REFERENCE', mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL, rationale = 'Data Cloud rule: primary = Data Modernization unless the item is a marketing/ad activation target (PCE), consent/privacy (PCE-06) or AI grounding (AGW-07).' WHERE si_id = 'SI-DC-038'")
        conn.commit()
        conn.execute("SET ROLE estimator_app")


# ---------------- companion proposals ----------------

def test_ac_m11_companion_proposals_are_listed_and_decided_by_a_person(client, conn, approved):
    reviewer = _reviewer(conn)
    sid = conn.execute(
        """INSERT INTO mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by, rationale)
           VALUES ('SI-AGF-003', 'OFF-DAO', 'OFF-DAO.C07', 'DELIVERS', 'M', 'AUTOLINK-v2@test', 'PROPOSED', 'AUTOLINK', 'autolink', 'companion rule C01') RETURNING secondary_id""").fetchone()["secondary_id"]
    listed = client.get("/api/offering-review/companions", headers=reviewer).json()
    assert listed["pending"] == 1 and listed["proposals"][0]["secondary_id"] == sid and listed["proposals"][0]["rationale"] == "companion rule C01"
    assert "SI-AGF-003" not in client.get("/api/offerings/OFF-DAO/scope-items", headers=TESTER).json()["si_ids"]
    r = client.post(f"/api/offering-review/secondary/{sid}/decision", headers=reviewer, json={"decision": "APPROVE"})
    assert r.status_code == 200 and r.json()["mapping_status"] == "APPROVED"
    assert "SI-AGF-003" in client.get("/api/offerings/OFF-DAO/scope-items", headers=TESTER).json()["si_ids"]
    assert client.get("/api/offering-review/companions", headers=reviewer).json()["pending"] == 0
    assert client.post(f"/api/offering-review/secondary/{sid}/decision", headers=reviewer, json={"decision": "REJECT"}).status_code == 409
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_SECONDARY_APPROVE'").fetchone()["n"] == 1


# ---------------- not estimable, the rules, alignment ----------------

def test_ac_m10_not_estimable_is_derived_and_clears_when_a_link_is_approved(client, conn, approved):
    reviewer = _reviewer(conn)
    body = client.get("/api/offering-review/not-estimable", headers=reviewer).json()
    assert body["count"] == 23 and body["capabilities"] == 70
    assert "OFF-DLP.C03" in {c["capability_id"] for c in body["not_estimable"]}
    # the first item for DLP.C03 is approved by a reviewer's decision: the capability becomes estimable, and newly so
    r = client.put("/api/offering-review/items/SI-FSC-087", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-DLP", "capability_id": "OFF-DLP.C03", "confidence": "M",
        "reason": "loan product catalogue is a lending capability", "override_reason": "SME: pricing configuration belongs to lending"})
    assert r.status_code == 200, r.text
    body = client.get("/api/offering-review/not-estimable", headers=reviewer).json()
    assert body["count"] == 22 and "OFF-DLP.C03" not in {c["capability_id"] for c in body["not_estimable"]}
    assert "OFF-DLP.C03" in {c["capability_id"] for c in body["newly_estimable"]}
    offerings = {o["offering_id"]: o for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]}
    assert offerings["OFF-DLP"]["capabilities_not_estimable"] == body["count"] - sum(1 for c in body["not_estimable"] if c["gtm_offering_id"] != "OFF-DLP")


def test_ac_m09_retiring_a_rule_the_reference_stands_on_is_refused_in_the_rule_s_words(client, conn):
    reviewer = _reviewer(conn)
    rules = client.get("/api/offering-review/service-rules", headers=reviewer).json()
    assert len(rules["rules"]) == 11 and len(rules["service_types"]) == 8
    assert (rules["reference_gate"]["service_ok"], rules["reference_gate"]["service_total"]) == (35, 35)
    r = client.post("/api/offering-review/rules/S03/active", headers=reviewer, json={"is_active": False, "reason": "trying"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RULE_CHANGE_BREAKS_REFERENCE", r.text
    assert "Rule change refused" in r.json()["detail"]["rule"]
    r = client.post("/api/offering-review/rules/R07/active", headers=reviewer, json={"is_active": False, "reason": "trying"})
    assert r.status_code == 409 and "244 of 257" in r.json()["detail"]["rule"]
    # a rule with no reference item behind it may be retired, audited
    r = client.post("/api/offering-review/rules/R12a/active", headers=reviewer, json={"is_active": False, "reason": "no FSC org-remediation item exists yet"})
    assert r.status_code == 200 and r.json()["is_active"] is False and r.json()["reference_gate"]["routing_ok"] == 257
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_RULE_ACTIVE' AND entity_id = 'R12a'").fetchone()["n"] == 1
    assert client.post("/api/offering-review/rules/X1/active", headers=reviewer, json={"is_active": False, "reason": "x"}).status_code == 404


def test_the_one_list_for_delivery_services_is_proposed_on_request_and_then_waits_on_capability_review(client, conn):
    reviewer = _reviewer(conn)
    before = _capability_side(conn)
    body = client.get("/api/offering-review/alignment", headers=reviewer).json()
    assert [r["si_id"] for r in body["services_without_classification"]] == [
        "SI-FSC-021", "SI-MC-014", "SI-MC-016", "SI-MC-023", "SI-MS-022", "SI-MS-029", "SI-MS-032", "SI-MS-033", "SI-MS-034", "SI-PERS-005", "SI-PERS-021", "SI-PERS-028"]
    assert {r["si_id"] for r in body["classified_services_not_delivery"]} == {"SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003"}
    r = client.post("/api/offering-review/alignment/propose", headers=reviewer)
    assert r.status_code == 200 and r.json()["proposed"] == 12
    after = _capability_side(conn)
    added = set(after) - set(before)
    assert len(added) == 12 and all(c[2] == "SERVICE_ACTIVITY" and c[3] == "PROPOSED" for c in added) and set(before) <= set(after)
    assert client.get("/api/offering-review/alignment", headers=reviewer).json()["services_without_classification"] == []
    assert client.post("/api/offering-review/alignment/propose", headers=reviewer).json()["proposed"] == 0


# ---------------- the registry ----------------

def test_ac_m08_one_alias_row_registers_a_platform_for_every_offering_whose_stack_has_it(client, conn):
    reviewer = _reviewer(conn)
    reg = client.get("/api/admin/platforms", headers=reviewer).json()
    assert len(reg["platforms"]) == 21 and sum(1 for p in reg["platforms"] if not p["in_gsim"]) == 10
    assert reg["tech_stack_pairs"] == 31 and len(reg["aliases"]) == 13
    assert reg["unregistered_gsim_platforms"] == []
    conn.execute("INSERT INTO gsim.platform (platform_name, platform_abbr) VALUES ('Tableau', 'TBL')")
    reg = client.get("/api/admin/platforms", headers=reviewer).json()
    assert [u["platform_name"] for u in reg["unregistered_gsim_platforms"]] == ["Tableau"]
    r = client.post("/api/admin/platforms/aliases", headers=reviewer, json={"gsim_platform": "Tableau", "platform_id": "PLT-TBL"})
    assert r.status_code == 201, r.text
    assert "OFF-DLP" in r.json()["offerings_unlocked"] and "OFF-AGW" in r.json()["offerings_now_valid"]
    assert conn.execute("SELECT mapping.platform_in_stack('nCino', 'OFF-PCE') AS ok").fetchone()["ok"] is False
    assert client.get("/api/admin/platforms", headers=reviewer).json()["tech_stack_pairs"] > 31
    assert client.post("/api/admin/platforms/aliases", headers=reviewer, json={"gsim_platform": "Tableau", "platform_id": "PLT-TBL"}).status_code == 409
    assert client.post("/api/admin/platforms/aliases", headers=reviewer, json={"gsim_platform": "Nope", "platform_id": "PLT-TBL"}).json()["detail"]["code"] == "UNKNOWN_GSIM_PLATFORM"
    assert client.post("/api/admin/platforms/aliases", headers=reviewer, json={"gsim_platform": "Tableau", "platform_id": "PLT-NOPE"}).json()["detail"]["code"] == "UNKNOWN_GTM_PLATFORM"
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PLATFORM_ALIAS_REGISTERED'").fetchone()["n"] == 1
    assert client.get("/api/admin/platforms", headers=TESTER).status_code == 403


# ---------------- membership on the reads ----------------

def test_ac_m06_membership_is_every_delivers_link_and_enabling_is_separate(client, conn, approved):
    for off in ("OFF-PCE", "OFF-DMOD"):
        assert "SI-DC-050" in client.get(f"/api/offerings/{off}/scope-items", headers=TESTER).json()["si_ids"]
    dao = client.get("/api/offerings/OFF-DAO/scope-items", headers=TESTER, params={"include_enabling": "true"}).json()
    assert "SI-FSC-069" not in dao["builds"] and "SI-FSC-069" in dao["enables"]
    assert dao["total"] == len(dao["builds"]) and dao["total_with_enabling"] >= dao["total"]
    body = client.get("/api/scope-items/SI-FSC-069/offerings", headers=TESTER).json()
    assert [o["offering_id"] for o in body["builds"]] == ["OFF-FSCP"] and {e["offering_id"] for e in body["enables"]} == {"OFF-DAO", "OFF-DLP"}
    rail = {o["offering_id"]: o for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]}
    assert rail["OFF-DAO"]["enabling_count"] > 0
    assert sum(o["item_count"] for o in rail.values()) == conn.execute(
        "SELECT count(*) AS n FROM (SELECT DISTINCT si_id, gtm_offering_id FROM mapping.v_scope_item_offering_membership WHERE link_type = 'DELIVERS') t").fetchone()["n"]
    assert conn.execute("SELECT count(DISTINCT si_id) AS n FROM mapping.v_scope_item_offering_membership WHERE link_type = 'DELIVERS'").fetchone()["n"] == 257
    multi = conn.execute("SELECT count(*) AS n FROM (SELECT si_id FROM mapping.v_scope_item_offering_membership WHERE link_type = 'DELIVERS' GROUP BY si_id HAVING count(DISTINCT gtm_offering_id) >= 2) t").fetchone()["n"]
    assert multi == 48
