"""The traceability objects (PLAN.md §35, re-cut by §37 / migration 0019):
the offering mapping of record beside the catalogue per Scope Item
(offering.v_rail_agreement), the gap register (offering.v_gap_register), the
catalogue offering coverage (offering.v_catalogue_offering_coverage), and the
endpoints and connector tools that read them. The reviewed decision is the
link; where the catalogue's own derivation reads differently, the catalogue
bridges are the steward's worklist to align, never the other way round; a
GAP is an IP signal and carries no sub-verdict.
"""
import pytest

from app.mcp.tools import CATALOGUE
from conftest import TESTER, grant, make_estimate

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}
VERDICTS = {"ALIGNED", "CATALOGUE_TO_ALIGN", "CATALOGUE_UNMAPPED", "GAP", "NOT_APPLICABLE", "NO_DECISION"}


@pytest.fixture
def reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def _rows(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def test_one_agreement_row_per_published_item_and_the_verdict_follows_from_its_own_columns(conn, approved):
    rows = _rows(conn, "SELECT * FROM offering.v_rail_agreement")
    published = conn.execute("SELECT count(*) AS n FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'").fetchone()["n"]
    assert len(rows) == published == len({r["si_id"] for r in rows}) == 387
    for r in rows:
        assert r["verdict"] in VERDICTS, r["si_id"]
        reaches = set(r["catalogue_reaches"])
        # the platform-declared reach is kept apart and never decides a verdict
        assert not reaches & set(r["catalogue_platform_declared"]), r["si_id"]
        if r["link_status"] in ("ENABLING", "DELIVERY_SERVICE"):
            expected = "NOT_APPLICABLE"
        elif r["link_status"] == "PRODUCTISED":
            expected = "ALIGNED" if r["catalogue_offering_id"] in reaches else ("CATALOGUE_UNMAPPED" if not reaches else "CATALOGUE_TO_ALIGN")
        elif r["link_status"] == "GAP":
            expected = "GAP"   # an IP signal, whatever the catalogue reaches
        else:
            expected = "NO_DECISION"
        assert r["verdict"] == expected, (r["si_id"], r["verdict"], expected)
        if r["link_status"] == "PRODUCTISED":
            assert r["catalogue_offering_id"] is not None   # every contract offering has a catalogue twin
        assert r["capability_reached"] == (r["sub_capabilities"] > 0)


def test_the_verdict_counts_partition_the_decisions_and_the_dq_view_is_the_steward_s_worklist(conn, approved):
    by = {r["verdict"]: r["n"] for r in _rows(conn, "SELECT verdict, count(*) AS n FROM offering.v_rail_agreement GROUP BY 1")}
    # v1.35.0: with every amendment approved no productised decision is CATALOGUE_TO_ALIGN; four items with no
    # sub-capability stay CATALOGUE_UNMAPPED
    assert by["ALIGNED"] + by.get("CATALOGUE_TO_ALIGN", 0) + by.get("CATALOGUE_UNMAPPED", 0) == 257
    assert by["GAP"] == 25
    assert by["NOT_APPLICABLE"] == 105 and "NO_DECISION" not in by
    dq = conn.execute("SELECT count(*) AS n FROM offering.v_dq_catalogue_to_align").fetchone()["n"]
    assert dq == by.get("CATALOGUE_TO_ALIGN", 0) + by.get("CATALOGUE_UNMAPPED", 0) > 0
    assert {r["verdict"] for r in _rows(conn, "SELECT DISTINCT verdict FROM offering.v_dq_catalogue_to_align")} <= {"CATALOGUE_TO_ALIGN", "CATALOGUE_UNMAPPED"}
    assert conn.execute("SELECT offering_catalogue_to_align FROM offering.v_overview").fetchone()["offering_catalogue_to_align"] == dq
    # the catalogue already aligns with the mapping of record on well over a third of the productised decisions, and the
    # derivation's first pick is a tie-break for many items: the steward's note, never the link
    assert by["ALIGNED"] >= 100
    assert conn.execute("SELECT count(*) AS n FROM offering.v_rail_agreement WHERE catalogue_first_is_tie_break").fetchone()["n"] > 50


def test_named_items_trace_both_ways(conn, approved):
    a = {r["si_id"]: r for r in _rows(conn, "SELECT * FROM offering.v_rail_agreement WHERE si_id IN ('SI-DC-027', 'SI-FSC-001')")}
    # SI-DC-027: Data Modernization, data product, capability; the catalogue's matrix reaches Data Modernization too
    assert a["SI-DC-027"]["verdict"] == "ALIGNED" and a["SI-DC-027"]["catalogue_offering_id"] == "OFF-DATA-MOD"
    assert a["SI-DC-027"]["data_product_offering_id"] and a["SI-DC-027"]["capability_id"] == "OFF-DMOD.C01" and a["SI-DC-027"]["capability_reached"]
    # SI-FSC-001: decided FSCP; since 0024 the FSC Platform matrix lists its sub-capability (approved amendment) and the
    # derivation ranks the contracted eight only — ALIGNED, with the first pick a tie with DAO that is reported, not broken
    assert a["SI-FSC-001"]["verdict"] == "ALIGNED" and "OFF-FSC-PLATFORM" in a["SI-FSC-001"]["catalogue_reaches_contracted"]
    assert not a["SI-FSC-001"]["catalogue_reaches_uncontracted"] and a["SI-FSC-001"]["catalogue_first_is_tie_break"]


def test_before_anything_is_approved_every_productised_decision_is_catalogue_unmapped(conn):
    by = {r["verdict"]: r["n"] for r in _rows(conn, "SELECT verdict, count(*) AS n FROM offering.v_rail_agreement GROUP BY 1")}
    assert by == {"CATALOGUE_UNMAPPED": 257, "NOT_APPLICABLE": 105, "GAP": 25}


def test_the_gap_register_carries_the_items_the_steward_s_note_and_the_name_hint_without_sub_verdicts(conn, approved):
    reg = {r["gap_cluster_id"]: r for r in _rows(conn, "SELECT * FROM offering.v_gap_register")}
    assert set(reg) == {"GC-FBK", "GC-SEC", "GC-SALES", "GC-WLTH", "GC-INS", "GC-INT"}
    assert sum(r["item_count"] for r in reg.values()) == 25
    for r in reg.values():
        assert r["item_count"] == len(r["si_ids"])
        assert r["estimates"] == r["estimate_lines"] == 0 and r["estimate_hours"] == 0
        for gone in ("items_outside_catalogue", "items_in_uncontracted_offering", "items_contested"):
            assert gone not in r   # a gap is an IP signal; the catalogue never grades it
    # GC-INT names a catalogue offering the contract does not carry: still a gap until that offering is contracted
    assert reg["GC-INT"]["catalogue_offering_named_alike"] == "OFF-API-INTEG" and reg["GC-INT"]["item_count"] == 0
    assert all(reg[g]["catalogue_offering_named_alike"] is None for g in reg if g != "GC-INT")


def test_estimate_lines_resolved_to_a_gap_show_in_the_register_with_their_hours_live_revisions_only(client, conn, writer, approved):
    est, rev = make_estimate(client)
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-087"})   # GC-FBK survey item
    assert r.status_code == 201, r.text
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["offering_resolution"]["method"] == "NOT_PRODUCTISED" and line["offering_resolution"]["gap_cluster_id"] == "GC-FBK"
    hours = line["current_hours"]   # what the line says now; the register prints the same figure as the revision screen
    g = conn.execute("SELECT * FROM offering.v_gap_register WHERE gap_cluster_id = 'GC-FBK'").fetchone()
    assert (g["estimates"], g["estimate_lines"], float(g["estimate_hours"])) == (1, 1, float(hours)) and float(hours) > 0
    assert conn.execute("SELECT offering_gap_estimate_lines FROM offering.v_overview").fetchone()["offering_gap_estimate_lines"] == 1
    # a new revision supersedes the first: the line is counted once, in the live revision
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)
    g = conn.execute("SELECT * FROM offering.v_gap_register WHERE gap_cluster_id = 'GC-FBK'").fetchone()
    assert (g["estimates"], g["estimate_lines"]) == (1, 1)


def test_the_catalogue_coverage_names_the_five_offerings_the_contract_does_not_carry(conn, approved):
    cov = {r["catalogue_offering_id"]: r for r in _rows(conn, "SELECT * FROM offering.v_catalogue_offering_coverage")}
    assert len(cov) == 13 and {k for k, v in cov.items() if not v["is_contracted"]} == {"OFF-API-INTEG", "OFF-FRAUD-COMP", "OFF-LOYALTY", "OFF-MMS", "OFF-PMI"}
    assert cov["OFF-FSC-PLATFORM"]["contract_offering_id"] == "OFF-FSCP" and cov["OFF-FSC-PLATFORM"]["items_decided"] == 53
    api = cov["OFF-API-INTEG"]
    # since 0024 an uncontracted offering is never a first pick and the L2 matrix no longer reaches it (what remains is the L3 basis)
    assert api["items_decided"] == 0 and api["items_reached"] < 50 and api["items_first_pick"] == 0
    assert api["first_pick_productised_elsewhere"] + api["first_pick_enabling"] + api["first_pick_delivery_service"] + api["first_pick_gap"] <= api["items_first_pick"]
    assert conn.execute("SELECT offering_catalogue_offerings_uncontracted FROM offering.v_overview").fetchone()["offering_catalogue_offerings_uncontracted"] == 5


def test_the_traceability_endpoint_counts_and_lists_and_refuses_an_unknown_verdict(client, conn, reviewer, approved):
    assert client.get("/api/offering-review/traceability", headers=TESTER).status_code == 403
    body = client.get("/api/offering-review/traceability", headers=reviewer).json()
    assert body["published"] == 387 and {v["verdict"] for v in body["verdicts"]} == VERDICTS
    assert sum(v["items"] for v in body["verdicts"]) == 387 and all(v["meaning"] for v in body["verdicts"])
    assert next(v["items"] for v in body["verdicts"] if v["verdict"] == "CATALOGUE_TO_ALIGN") == 0   # v1.35.0: every amendment approved
    differs = client.get("/api/offering-review/traceability", headers=reviewer, params={"verdict": "CATALOGUE_UNMAPPED", "limit": 5}).json()
    assert differs["total"] == next(v["items"] for v in body["verdicts"] if v["verdict"] == "CATALOGUE_UNMAPPED") == 4 and len(differs["items"]) == 4
    item = differs["items"][0]
    assert item["verdict"] == "CATALOGUE_UNMAPPED" and item["offering_id"] == item["gtm_offering_id"] and item["catalogue_offering_id"] not in item["catalogue_reaches"]
    for old in ("MAYBE", "AGREES", "DIFFERS", "GAP_CONTESTED"):   # the pre-0019 vocabulary is gone
        assert client.get("/api/offering-review/traceability", headers=reviewer, params={"verdict": old}).status_code == 422


def test_the_gaps_endpoint_and_the_item_s_offerings_carry_the_alignment(client, conn, reviewer, approved):
    body = client.get("/api/offering-review/gaps", headers=reviewer).json()
    assert {g["gap_cluster_id"] for g in body["gaps"]} == {"GC-FBK", "GC-SEC", "GC-SALES", "GC-WLTH", "GC-INS", "GC-INT"}
    assert body["totals"]["gap_items"] == 25 and body["totals"]["catalogue_offerings"] == 13 and body["totals"]["catalogue_offerings_uncontracted"] == 5
    assert len(body["catalogue_coverage"]) == 13 and "IP signal" in body["note"]
    assert all("items_contested" not in g for g in body["gaps"])
    offs = client.get("/api/scope-items/SI-DC-027/offerings", headers=TESTER).json()
    ca = offs["catalogue_alignment"]
    assert ca["verdict"] == "ALIGNED" and ca["catalogue_offering_id"] == "OFF-DATA-MOD" and "OFF-DATA-MOD" in ca["catalogue_reaches"]
    assert "rail_agreement" not in offs and "catalogue_evidence" not in offs
    # SI-FSC-113 is reached since the owner approved the single-item amendments (v1.35.0); SI-AGF-010 addresses no
    # sub-capability, so the catalogue reaches nothing for it
    fsc = client.get("/api/scope-items/SI-FSC-113/offerings", headers=TESTER).json()["catalogue_alignment"]
    assert fsc["verdict"] == "ALIGNED" and "OFF-FSC-PLATFORM" in fsc["catalogue_reaches_contracted"] and not fsc["catalogue_reaches_uncontracted"]
    agf = client.get("/api/scope-items/SI-AGF-010/offerings", headers=TESTER).json()["catalogue_alignment"]
    assert agf["verdict"] == "CATALOGUE_UNMAPPED" and not agf["catalogue_reaches"] and agf["catalogue_tied"] == []


def test_the_connector_names_the_two_tools(client):
    names = {t.name for t in CATALOGUE}
    assert {"offering_traceability", "offering_gaps", "offering_trace", "delivery_service_disagreement"} <= names
    by = {t.name: t for t in CATALOGUE}
    assert by["offering_traceability"].path == "/api/offering-review/traceability" and not by["offering_traceability"].writes
    assert by["offering_gaps"].path == "/api/offering-review/gaps" and not by["offering_gaps"].writes


def test_the_console_points_at_the_gap_register_when_live_estimate_lines_resolve_to_a_gap(client, conn, writer, approved):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    steward = {"X-Dev-User": "steward@zennify.com"}
    before = client.get("/api/admin/overview", headers=steward).json()
    assert before["counts"]["offering_gap_estimate_lines"] == 0 and not [a for a in before["attention"] if "gap cluster" in a["what"]]
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-087"})
    after = client.get("/api/admin/overview", headers=steward).json()
    assert after["counts"]["offering_gap_estimate_lines"] == 1 and after["counts"]["offering_gap_items"] == 25
    row = next(a for a in after["attention"] if "gap cluster" in a["what"])
    assert row["to"] == "/admin/offering?panel=gaps"
