"""PLAN.md §45 / migration 0024: the capability catalogue identifies the offering being built.

The owner's amendments to the catalogue's offering matrix are governed rows beside the verbatim
reference tables; the effective matrix is the crosswalked eight offerings' rows plus approved
additions minus approved removals; the derivation ranks tech-stack-first, specificity-weighted,
among those eight, and reports a tie at the top instead of breaking it alphabetically.
"""
import psycopg
import pytest

from app.modules.data_quality import DQ_VIEWS


def _rows(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def test_the_amendments_arrive_with_the_seed_from_the_checksummed_source(conn):
    by = {r["mapping_status"]: r["n"] for r in _rows(conn, "SELECT mapping_status, count(*) AS n FROM mapping.offering_matrix_amendment GROUP BY 1")}
    # 45 rows approved on 2026-10-07 with the analysis, the 21 single-item rows approved by the owner the same day (v1.35.0)
    assert by == {"APPROVED": 66}
    # every approved row carries the owner's review; nothing waits on the steward
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_matrix_amendment WHERE mapping_status = 'APPROVED' AND (reviewed_by <> 'owner' OR reviewed_at IS NULL)").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_offering_matrix_amendments_pending").fetchone()["n"] == 0
    assert DQ_VIEWS["v_offering_matrix_amendments_pending"] == "mapping"
    # every row names a crosswalked offering, a current-release sub-capability and at least one Scope Item of the master
    assert conn.execute("""SELECT count(*) AS n FROM mapping.offering_matrix_amendment a
                            WHERE NOT EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk x WHERE x.catalogue_offering_id = a.catalogue_offering_id)
                               OR cardinality(a.evidence_si_ids) = 0
                               OR EXISTS (SELECT 1 FROM unnest(a.evidence_si_ids) s WHERE NOT EXISTS (SELECT 1 FROM gsim.scope_item g WHERE g.si_id = s))""").fetchone()["n"] == 0
    # 45 of them are supported by two or more Scope Items, 21 by one
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_matrix_amendment WHERE cardinality(evidence_si_ids) >= 2").fetchone()["n"] == 45


UPSERT = """INSERT INTO mapping.offering_matrix_amendment (release_id, catalogue_offering_id, sub_cap_id, action, rationale, evidence_si_ids, mapping_status, proposed_by, reviewed_by, reviewed_at)
            SELECT release_id, 'OFF-DAO', 'P2C4.2.5', 'ADD', %s, ARRAY['SI-EXP-001'], %s, 'again', %s, %s FROM capref.capability_release WHERE is_current
            ON CONFLICT (release_id, catalogue_offering_id, sub_cap_id) DO UPDATE
               SET mapping_status = EXCLUDED.mapping_status, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at,
                   rationale = EXCLUDED.rationale, evidence_si_ids = EXCLUDED.evidence_si_ids
             WHERE mapping.offering_matrix_amendment.mapping_status = 'PROPOSED' AND mapping.offering_matrix_amendment.reviewed_by IS NULL"""


def test_the_seed_is_idempotent_follows_the_source_on_an_untouched_proposed_row_and_never_overwrites_a_review(conn):
    """The seed's conflict clause (seed/load_matrix_amendments.py): an untouched PROPOSED row follows the source —
    that is how the owner's approval of the 21 single-item rows reached a database already holding them — while a
    row a person reviewed, approved or rejected never moves."""
    # a reviewed row: the source cannot move it
    conn.execute("UPDATE mapping.offering_matrix_amendment SET mapping_status = 'REJECTED', reviewed_by = 'steward', reviewed_at = now() WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'")
    conn.execute(UPSERT, ("again", "APPROVED", "owner", "2026-10-07"))
    r = conn.execute("SELECT mapping_status, reviewed_by, rationale FROM mapping.offering_matrix_amendment WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'").fetchone()
    assert (r["mapping_status"], r["reviewed_by"]) == ("REJECTED", "steward") and r["rationale"] != "again"
    # an untouched proposed row: the source's approval reaches it
    conn.execute("UPDATE mapping.offering_matrix_amendment SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'")
    conn.execute(UPSERT, ("approved by the owner", "APPROVED", "owner", "2026-10-07"))
    r = conn.execute("SELECT mapping_status, reviewed_by, rationale FROM mapping.offering_matrix_amendment WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'").fetchone()
    assert (r["mapping_status"], r["reviewed_by"], r["rationale"]) == ("APPROVED", "owner", "approved by the owner")
    assert conn.execute("SELECT count(*) AS n FROM mapping.offering_matrix_amendment").fetchone()["n"] == 66


def test_the_effective_matrix_is_the_crosswalked_eight_plus_approved_additions_minus_approved_removals(conn):
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_offering_matrix m WHERE NOT EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk x WHERE x.catalogue_offering_id = m.offering_id)").fetchone()["n"] == 0
    by = {r["source"]: r["n"] for r in _rows(conn, "SELECT source, count(*) AS n FROM mapping.v_offering_matrix GROUP BY 1")}
    assert by["AMENDMENT"] == 66 and by["CATALOGUE"] > 400
    assert conn.execute("SELECT count(DISTINCT offering_id) AS n FROM mapping.v_offering_matrix").fetchone()["n"] == 8
    # a proposed addition is not in the matrix; approving it puts it there; an approved removal takes a catalogue row out
    key = tuple(conn.execute("SELECT release_id, catalogue_offering_id, sub_cap_id FROM mapping.offering_matrix_amendment WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'").fetchone().values())
    q = "SELECT count(*) AS n FROM mapping.v_offering_matrix WHERE release_id = %s AND offering_id = %s AND sub_cap_id = %s"
    assert conn.execute(q, key).fetchone()["n"] == 1
    conn.execute("UPDATE mapping.offering_matrix_amendment SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE release_id = %s AND catalogue_offering_id = %s AND sub_cap_id = %s", key)
    assert conn.execute(q, key).fetchone()["n"] == 0 and conn.execute("SELECT count(*) AS n FROM mapping.v_offering_matrix_amendments_pending").fetchone()["n"] == 1
    conn.execute("UPDATE mapping.offering_matrix_amendment SET mapping_status = 'APPROVED', reviewed_by = 'steward', reviewed_at = now() WHERE release_id = %s AND catalogue_offering_id = %s AND sub_cap_id = %s", key)
    assert conn.execute(q, key).fetchone()["n"] == 1
    cat = conn.execute("SELECT release_id, offering_id, sub_cap_id FROM mapping.v_offering_matrix WHERE source = 'CATALOGUE' AND offering_id = 'OFF-DAO' LIMIT 1").fetchone()
    conn.execute("""INSERT INTO mapping.offering_matrix_amendment (release_id, catalogue_offering_id, sub_cap_id, action, rationale, evidence_si_ids, mapping_status, proposed_by, reviewed_by, reviewed_at)
                    VALUES (%s, %s, %s, 'REMOVE', 'steward test', ARRAY[]::text[], 'APPROVED', 'test', 'steward', now())""", (cat["release_id"], cat["offering_id"], cat["sub_cap_id"]))
    assert conn.execute(q, (cat["release_id"], cat["offering_id"], cat["sub_cap_id"])).fetchone()["n"] == 0
    # a row that is not PROPOSED must say who reviewed it
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("UPDATE mapping.offering_matrix_amendment SET reviewed_by = NULL, reviewed_at = NULL WHERE catalogue_offering_id = 'OFF-DAO' AND sub_cap_id = 'P2C4.2.5'")


def test_the_derivation_ranks_the_contracted_eight_stack_first_and_reports_a_tie(conn, approved):
    assert conn.execute("SELECT count(*) AS n FROM mapping.v_scope_item_offering_derived d WHERE NOT EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk x WHERE x.catalogue_offering_id = d.offering_id)").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM (SELECT si_id FROM mapping.v_scope_item_offering_derived WHERE is_primary GROUP BY 1 HAVING count(*) <> 1) t").fetchone()["n"] == 0
    # a MULTIPLE_CANDIDATES row never stands alone: two or more offerings tie at the top, the primary among them
    assert conn.execute("""SELECT count(*) AS n FROM (SELECT si_id, count(*) AS n, bool_or(is_primary) AS has_primary
                                                        FROM mapping.v_scope_item_offering_derived WHERE alignment_status = 'MULTIPLE_CANDIDATES' GROUP BY 1) t
                            WHERE n < 2 OR NOT has_primary""").fetchone()["n"] == 0
    # the primary sits on a Platform in its offering's stack whenever any candidate does
    assert conn.execute("""
        WITH st AS (SELECT d.si_id, d.offering_id, d.is_primary,
                           EXISTS (SELECT 1 FROM gsim.scope_item s JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = d.offering_id
                                     JOIN offering.offering_tech_stack t ON t.offering_id = x.offering_id AND t.gsim_platform = s.platform_name WHERE s.si_id = d.si_id) AS in_stack
                      FROM mapping.v_scope_item_offering_derived d)
        SELECT count(*) AS n FROM st p WHERE p.is_primary AND NOT p.in_stack AND EXISTS (SELECT 1 FROM st o WHERE o.si_id = p.si_id AND o.in_stack)""").fetchone()["n"] == 0
    # SI-FSC-001 (decided FSC Platform, on the FSC platform): DAO and FSC Platform both list Customer Context Visibility
    # and both are built on the platform — a tie, reported, with the record among the tied; before 0024 the alphabet named DAO
    rows = {r["offering_id"]: r for r in _rows(conn, "SELECT * FROM mapping.v_scope_item_offering_derived WHERE si_id = 'SI-FSC-001'")}
    assert {k for k, v in rows.items() if v["alignment_status"] == "MULTIPLE_CANDIDATES"} >= {"OFF-DAO", "OFF-FSC-PLATFORM"}
    # SI-DC-027 (Data Modernization, Snowflake): named uniquely
    r = conn.execute("SELECT offering_id, alignment_status FROM mapping.v_scope_item_offering_derived WHERE si_id = 'SI-DC-027' AND is_primary").fetchone()
    assert (r["offering_id"], r["alignment_status"]) == ("OFF-DATA-MOD", "ALIGNED")
    # over the productised items of record: the record named uniquely for well over half, another offering named for a handful
    s = conn.execute("""
        WITH rec AS (SELECT m.si_id, x.catalogue_offering_id AS twin FROM offering.scope_item_mapping m JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = m.offering_id
                      WHERE m.status = 'PRODUCTISED' AND m.mapping_status = 'APPROVED'),
             d AS (SELECT si_id, offering_id, alignment_status FROM mapping.v_scope_item_offering_derived WHERE is_primary)
        SELECT count(*) AS items,
               count(*) FILTER (WHERE d.offering_id = r.twin AND d.alignment_status <> 'MULTIPLE_CANDIDATES') AS named,
               count(*) FILTER (WHERE d.alignment_status = 'MULTIPLE_CANDIDATES') AS tied,
               count(*) FILTER (WHERE d.offering_id IS NOT NULL AND d.offering_id <> r.twin AND d.alignment_status <> 'MULTIPLE_CANDIDATES') AS named_other
          FROM rec r LEFT JOIN d ON d.si_id = r.si_id""").fetchone()
    # (the fixture approves every Platform bridge, the unverified ones included, so more items are named another than in
    #  the audited state Development is in — 5 there, PLAN.md §45.4)
    assert s["items"] == 257 and s["named"] >= 150 and s["named_other"] <= 40 and s["tied"] < 100 and s["named"] > 4 * s["named_other"]
    # the rails and the agreement view read the same derivation: no verdict names an uncontracted offering any more
    assert conn.execute("SELECT count(*) AS n FROM offering.v_rail_agreement WHERE cardinality(catalogue_reaches_uncontracted) > 0").fetchone()["n"] == 0


def test_a_tie_is_listed_wherever_the_item_is_traced(client, conn, writer, approved):
    """The owner, 2026-10-07: an FSC Platform item may sit under Digital Account Opening too, so long as both are
    listed when it is traced in the estimate. The item endpoint and every estimate line name the tied offerings;
    the line's offering of record stays the link."""
    from conftest import TESTER, make_estimate
    item = client.get("/api/scope-items/SI-FSC-001/offerings", headers=TESTER).json()
    assert set(item["catalogue_alignment"]["catalogue_tied"]) >= {"OFF-DAO", "OFF-FSC-PLATFORM"}
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-001"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-027"})
    lines = {ln["si_id"]: ln for ln in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]}
    fsc = lines["SI-FSC-001"]
    assert fsc["offering_resolution"]["offering_id"] == "OFF-FSCP" and set(fsc["catalogue_tied"]) >= {"OFF-DAO", "OFF-FSCP"}
    assert {c["offering_id"] for c in fsc["catalogue_candidates"] if c["tied"]} == set(fsc["catalogue_tied"])
    dc = lines["SI-DC-027"]
    assert dc["catalogue_tied"] == [] and dc["catalogue_candidates"][0]["offering_id"] == "OFF-DMOD" and dc["catalogue_candidates"][0]["is_primary"]
