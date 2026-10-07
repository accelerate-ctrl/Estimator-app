"""The catalogue aligned to the productised offerings, evaluated per Scope Item
(PLAN.md §38, migration 0020): offering.v_scope_item_alignment and
v_alignment_summary, the alignment endpoint that writes approved commercial
inclusions (mapping.scope_item_offering_exception) for every offering of record
the catalogue's matrix does not reach, and the connector tools. The accuracy
(sub-capabilities vs the offering's catalogue matrix) is measured, never changed.
"""
import pytest

from app.mcp.tools import CATALOGUE
from conftest import TESTER, grant

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}
ACCURACY = {"SUPPORTED", "PARTIAL", "UNSUPPORTED", "NO_SUB_CAPABILITY", "NOT_APPLICABLE"}
REACH = {"MATRIX", "EXCEPTION", "NONE"}


@pytest.fixture
def reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def _rows(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def _twins(conn, offerings):
    return {r["catalogue_offering_id"] for r in _rows(conn, "SELECT catalogue_offering_id FROM offering.offering_catalogue_crosswalk WHERE offering_id = ANY(%s)", list(offerings))}


def test_one_alignment_row_per_published_item_and_the_measures_follow_from_their_own_columns(conn, approved):
    rows = _rows(conn, "SELECT * FROM offering.v_scope_item_alignment")
    assert len(rows) == 387 == len({r["si_id"] for r in rows})
    matrix = {}
    # the effective matrix (0024): the catalogue's rows for the crosswalked eight plus the approved amendments
    for r in _rows(conn, "SELECT offering_id, sub_cap_id FROM mapping.v_offering_matrix m JOIN capref.capability_release c ON c.release_id = m.release_id AND c.is_current"):
        matrix.setdefault(r["offering_id"], set()).add(r["sub_cap_id"])
    for r in rows:
        assert r["accuracy"] in ACCURACY and (r["offering_reach"] in REACH or r["offering_reach"] is None), r["si_id"]
        assert r["is_of_record"] == (r["link_status"] == "PRODUCTISED" and r["mapping_status"] == "APPROVED")
        assert r["sub_capabilities"] == len(r["sub_cap_ids"]) == len(r["sub_cap_names"])
        assert set(r["catalogue_twins"]) == _twins(conn, r["offerings_of_record"]), r["si_id"]
        listed = set().union(*(matrix.get(t, set()) for t in r["catalogue_twins"])) if r["catalogue_twins"] else set()
        assert set(r["sub_caps_in_matrix"]) == set(r["sub_cap_ids"]) & listed and set(r["sub_caps_outside_matrix"]) == set(r["sub_cap_ids"]) - listed
        if not r["is_of_record"]:
            assert r["accuracy"] == "NOT_APPLICABLE" and r["offering_reach"] is None
            continue
        assert r["offerings_of_record"] and r["offerings_of_record"][0] == r["offering_id"]   # primary first
        expected = ("NO_SUB_CAPABILITY" if not r["sub_cap_ids"] else "SUPPORTED" if not r["sub_caps_outside_matrix"]
                    else "PARTIAL" if r["sub_caps_in_matrix"] else "UNSUPPORTED")
        assert r["accuracy"] == expected, (r["si_id"], r["accuracy"], expected)
        assert set(r["twins_reached_by_matrix"]) | set(r["twins_reached_by_exception"]) | set(r["twins_unreached"]) == set(r["catalogue_twins"])
        assert r["offering_reach"] == ("NONE" if r["twins_unreached"] or not r["catalogue_twins"] else "EXCEPTION" if r["twins_reached_by_exception"] else "MATRIX")


def test_before_the_alignment_the_matrix_reaches_a_minority_and_the_accuracy_is_the_catalogue_s_finding(conn, approved):
    by = {(r["accuracy"], r["offering_reach"]): r["n"] for r in _rows(conn, "SELECT accuracy, offering_reach, count(*) AS n FROM offering.v_scope_item_alignment WHERE is_of_record GROUP BY 1, 2")}
    assert sum(by.values()) == 257
    # (the fixture approves every Platform bridge; the audit script approves the verified ones only, so its figures differ)
    # since 0024 (PLAN.md §45) the effective matrix carries the owner's approved amendments and the derivation ranks the
    # contracted eight only: the matrix reaches the offering of record for 236 items (was 129) and the sub-capabilities
    # support it for 136 (was 37); 21 items still need the alignment's inclusion
    # v1.35.0 (PLAN.md §46): all 66 amendments approved — the matrix reaches 240, 17 still need the inclusion; no item is UNSUPPORTED
    assert sum(n for (a, rch), n in by.items() if rch == "NONE") == 17 and sum(n for (a, rch), n in by.items() if rch == "MATRIX") == 240
    assert sum(n for (a, rch), n in by.items() if a == "SUPPORTED") == 208 and sum(n for (a, rch), n in by.items() if a == "UNSUPPORTED") == 0
    # SI-FSC-001 addresses Customer Context Visibility (360): the FSC Platform matrix lists it since the approved amendment,
    # so the item is SUPPORTED and reached by the matrix (tied with DAO, which also lists it — reported as a tie)
    a = conn.execute("SELECT * FROM offering.v_scope_item_alignment WHERE si_id = 'SI-FSC-001'").fetchone()
    assert a["offerings_of_record"] == ["OFF-FSCP"] and a["catalogue_twins"] == ["OFF-FSC-PLATFORM"]
    assert a["sub_cap_ids"] == ["P2C3.4.1"] and a["sub_caps_outside_matrix"] == [] and a["accuracy"] == "SUPPORTED" and a["offering_reach"] == "MATRIX"
    summary = {r["offering_id"]: r for r in _rows(conn, "SELECT * FROM offering.v_alignment_summary")}
    assert "OFF-DMOD-D01" not in summary and summary["OFF-FSCP"]["items"] == 57 and summary["OFF-FSCP"]["unreached"] == 6
    assert summary["OFF-FSCP"]["unsupported"] == 0 and "P2C3.4.1" not in summary["OFF-FSCP"]["sub_caps_outside_matrix"]


def test_the_alignment_writes_approved_inclusions_for_every_unreached_twin_and_is_idempotent(client, conn, reviewer, approved):
    assert client.post("/api/offering-review/alignment", headers=TESTER, json={}).status_code == 403
    dry = client.post("/api/offering-review/alignment", headers=reviewer, json={"dry_run": True}).json()
    assert dry["dry_run"] and len(dry["written"]) == 19 and dry["links_of_record"] == 310 and dry["already_reached"] == 291
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_exception").fetchone()["n"] == 0   # a dry run writes nothing
    before = _rows(conn, "SELECT si_id, accuracy, sub_cap_ids FROM offering.v_scope_item_alignment ORDER BY si_id")
    r = client.post("/api/offering-review/alignment", headers=reviewer, json={"note": "aligned on the owner's instruction"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["written"]) == 19 and body["re_approved"] == [] and body["retired"] == []
    assert body["totals"]["unreached"] == 0 and body["totals"]["reached_by_exception"] == 17 and body["totals"]["reached_by_matrix"] == 240
    ex = _rows(conn, "SELECT * FROM mapping.scope_item_offering_exception")
    assert len(ex) == 19 and all(e["mapping_status"] == "APPROVED" and e["exception_type"] == "INCLUDE" and e["reviewed_by"] == REVIEWER["X-Dev-User"] for e in ex)
    assert all(e["rationale"].startswith("Aligned to the offering mapping of record") and "OFF-" in e["rationale"] for e in ex)
    # the catalogue now reaches every offering of record; the steward's to-align list is empty; the accuracy did not move
    assert conn.execute("SELECT count(*) AS n FROM offering.v_dq_catalogue_to_align").fetchone()["n"] == 0
    assert {r["verdict"] for r in _rows(conn, "SELECT DISTINCT verdict FROM offering.v_rail_agreement")} == {"ALIGNED", "GAP", "NOT_APPLICABLE"}
    assert _rows(conn, "SELECT si_id, accuracy, sub_cap_ids FROM offering.v_scope_item_alignment ORDER BY si_id") == before
    agf = conn.execute("SELECT * FROM offering.v_scope_item_alignment WHERE si_id = 'SI-AGF-011'").fetchone()
    assert agf["offering_reach"] == "EXCEPTION" and agf["twins_reached_by_exception"] == ["OFF-AGENTIC-WORKFORCE"] and agf["accuracy"] == "NO_SUB_CAPABILITY"
    # audited once, under the reviewer's name, through the API channel
    ev = conn.execute("SELECT * FROM audit.audit_event WHERE action = 'ALIGN_CATALOGUE_TO_OFFERINGS' ORDER BY event_id DESC LIMIT 1").fetchone()
    assert ev["actor"] == REVIEWER["X-Dev-User"] and ev["detail"]["written"] == 19 and ev["detail"]["note"] == "aligned on the owner's instruction"
    # a second run writes nothing
    again = client.post("/api/offering-review/alignment", headers=reviewer, json={}).json()
    assert again["written"] == [] and again["re_approved"] == [] and again["retired"] == [] and again["already_aligned"] == 19
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_offering_exception").fetchone()["n"] == 19


def test_an_inclusion_follows_the_decision_it_was_written_for(client, conn, reviewer, approved):
    client.post("/api/offering-review/alignment", headers=reviewer, json={})
    # the reviewer replaces SI-AGF-010's decision with a gap: the inclusion written for Agentic Workforce is no longer of record
    r = client.put("/api/offering-review/items/SI-AGF-010", headers=reviewer,
                   json={"link_status": "GAP", "gap_cluster_id": "GC-FBK", "reason": "test: the item is a gap"})
    assert r.status_code == 200, r.text
    again = client.post("/api/offering-review/alignment", headers=reviewer, json={}).json()
    assert again["retired"] == ["SI-AGF-010→OFF-AGENTIC-WORKFORCE"] and again["written"] == []
    e = conn.execute("SELECT mapping_status FROM mapping.scope_item_offering_exception WHERE si_id = 'SI-AGF-010'").fetchone()
    assert e["mapping_status"] == "RETIRED"   # nobody rejected it: the link it mirrored stopped being of record
    assert conn.execute("SELECT accuracy, offering_reach FROM offering.v_scope_item_alignment WHERE si_id = 'SI-AGF-010'").fetchone() == {"accuracy": "NOT_APPLICABLE", "offering_reach": None}


def test_the_alignment_endpoint_answers_per_item_which_offerings_and_which_sub_capabilities(client, conn, reviewer, approved):
    assert client.get("/api/offering-review/alignment", headers=TESTER).status_code == 403
    body = client.get("/api/offering-review/alignment", headers=reviewer, params={"si_id": "SI-DC-027"}).json()
    assert body["total"] == 1 and body["totals"]["items"] == 257 and body["to_align"]["write"] == 19
    item = body["items"][0]
    assert item["offerings_of_record"] == ["OFF-DMOD"] and item["data_product_offering_id"] and item["catalogue_twins"] == ["OFF-DATA-MOD"]
    # P4C1.8.3 (Data Segregation & Security Controls) is in Data Modernization's matrix since the approved amendment
    assert item["sub_cap_ids"] == ["P4C1.1.2", "P4C1.3.1", "P4C1.8.3"] and item["sub_caps_outside_matrix"] == [] and item["accuracy"] == "SUPPORTED" and item["offering_reach"] == "MATRIX"
    assert set(body["accuracy_meanings"]) == ACCURACY and set(body["reach_meanings"]) == REACH
    unsupported = client.get("/api/offering-review/alignment", headers=reviewer, params={"accuracy": "UNSUPPORTED", "offering": "OFF-FSCP", "limit": 500}).json()
    # v1.35.0: no FSCP item is UNSUPPORTED any more; the filter answers an empty, well-formed page
    assert unsupported["total"] == 0 and unsupported["items"] == []
    assert client.get("/api/offering-review/alignment", headers=reviewer, params={"accuracy": "GOOD"}).status_code == 422
    assert client.get("/api/offering-review/alignment", headers=reviewer, params={"reach": "MAYBE"}).status_code == 422
    # the item's own offerings payload carries the same answer
    offs = client.get("/api/scope-items/SI-DC-027/offerings", headers=TESTER).json()["catalogue_alignment"]
    assert offs["offerings_of_record"] == ["OFF-DMOD"] and offs["accuracy"] == "SUPPORTED" and offs["offering_reach"] == "MATRIX"
    assert offs["sub_cap_names"] == ["P4C1.1.2 Data Governance Operating Model", "P4C1.3.1 Enterprise Data Architecture", "P4C1.8.3 Data Segregation & Security Controls"]
    dq = client.get("/api/data-quality", headers=reviewer).json()
    assert dq["v_dq_alignment_unsupported"]["count"] == 49 and dq["v_dq_alignment_unsupported"]["schema"] == "offering"


def test_the_connector_names_the_alignment_tools(client):
    by = {t.name: t for t in CATALOGUE}
    assert by["catalogue_alignment"].path == "/api/offering-review/alignment" and not by["catalogue_alignment"].writes
    assert by["align_catalogue_to_offerings"].path == "/api/offering-review/alignment" and by["align_catalogue_to_offerings"].writes
    assert by["align_catalogue_to_offerings"].method == "POST" and "dry_run" in by["align_catalogue_to_offerings"].properties
