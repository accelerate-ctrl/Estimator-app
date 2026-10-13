"""An estimate line's offering follows the offering mapping of record (PLAN.md §42, v1.32.1).

The product owner, 2026-10-07: the workbook printed "Not resolved to an offering"
for productised Scope Items. Root cause: a line's resolution was computed once,
when the line was added, and copied verbatim into every later revision; nothing
re-resolved it when the decision it depended on was approved in bulk, replaced by
the loader, or approved after the line existed. These tests pin the four paths
that now close that gap.
"""
import io

import openpyxl

from conftest import TESTER, grant, make_estimate

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}
UNRESOLVED = "Not resolved to an offering"


def _reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def _approve_everything(conn):
    """What the `approved` fixture does — but AFTER lines exist, as it happened on Development."""
    conn.execute("UPDATE offering.scope_item_mapping SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE offering.scope_item_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now() WHERE NOT is_primary")


def _lines(client, rev):
    return client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]


def test_a_line_added_before_its_decision_was_approved_is_unresolved_until_something_re_resolves_it(client, conn, writer):
    # no `approved` fixture: every decision is PROPOSED, as on Development before 2026-10-06 19:21
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    assert _lines(client, rev)[0]["offering_label"] == UNRESOLVED       # the defect as found


def test_bulk_approval_resolves_the_lines_that_waited_for_it(client, conn, writer):
    reviewer = _reviewer(conn)
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    assert _lines(client, rev)[0]["offering_label"] == UNRESOLVED
    client.post("/api/offering-review/bulk-approve", headers=reviewer, json={"confidence": ["H"]})
    line = _lines(client, rev)[0]
    assert line["offering_resolution"]["offering_id"] == "OFF-AGW"
    assert line["offering_resolution"]["capability_name"] == "Agent Analytics & Performance"
    assert line["offering_label"].startswith("Agentic Workforce · Agent Analytics & Performance")


def test_the_deploy_time_repair_resolves_every_editable_revision(client, conn, writer):
    from app.offering_link import resolver
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-087"})          # a GAP item
    _approve_everything(conn)                                              # approved behind the application's back (loader, SQL)
    assert all(l["offering_label"] == UNRESOLVED for l in _lines(client, rev))
    result = resolver.repair_editable_revisions(conn)
    assert result["library_lines_unresolved_before"] >= 2 and result["library_lines_unresolved_after"] == 0
    labels = {l["si_id"]: l["offering_label"] for l in _lines(client, rev)}
    assert labels["SI-AGF-001"].startswith("Agentic Workforce · Agent Analytics & Performance")
    assert labels["SI-FSC-087"].startswith("Offering gap (IP signal)")
    # the attribution of record came with it
    att = conn.execute("SELECT offering_id FROM estimate.estimate_line_offering_attribution a JOIN estimate.estimate_line l ON l.line_id = a.line_id WHERE l.revision_id = %s AND l.si_id = 'SI-AGF-001'", (rev,)).fetchall()
    assert {a["offering_id"] for a in att} == {"OFF-AGW"}


def test_a_new_revision_re_resolves_what_it_carries_forward_and_keeps_an_override(client, conn, writer):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-002"})
    _approve_everything(conn)
    # an override made while the item was unresolved survives the new revision
    second = _lines(client, rev)[1]["line_id"]
    r = client.patch(f"/api/lines/{second}", headers=TESTER,
                     json={"override_capability_id": "OFF-CCM.C05", "override_reason": "the client buys it as contact centre"})
    assert r.status_code == 200, r.text
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER, json={}).json()["revision_id"]
    lines = {l["si_id"]: l for l in _lines(client, rev2)}
    assert lines["SI-AGF-001"]["offering_resolution"]["method"] == "OF_RECORD"
    assert lines["SI-AGF-001"]["offering_resolution"]["offering_id"] == "OFF-AGW"
    assert lines["SI-AGF-002"]["offering_resolution"]["method"] == "OVERRIDE"
    assert lines["SI-AGF-002"]["offering_resolution"]["capability_id"] == "OFF-CCM.C05"


def test_a_superseded_revision_prints_the_current_answer_marked_and_writes_nothing(client, conn, writer):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER, json={})         # rev is SUPERSEDED, holding NEW_ROW
    _approve_everything(conn)
    line = _lines(client, rev)[0]
    assert line["offering_resolution"]["from_current_record"] is True
    assert line["offering_label"].startswith("Agentic Workforce · Agent Analytics & Performance")
    assert line["offering_label"].endswith("(current mapping of record; this revision was frozen before the decision was approved)")
    # the stored row did not move: history is history (0022 would refuse it anyway)
    stored = conn.execute("SELECT method FROM offering.estimate_line_resolution WHERE line_id = %s", (line["line_id"],)).fetchone()
    assert stored["method"] == "NEW_ROW"
    # and the hours-by-offering table on that revision follows the printed answer
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert [row["bucket"] for row in payload["hours_by_offering"]] == ["OFF-AGW"]


def test_the_workbook_prints_the_offering_and_no_capability_column(client, conn, writer, approved):
    """§42 printed the offering's capability beside the offering. The product owner
    removed it (2026-10-13, PLAN.md §48): the offering column alone says what the
    line is sold as."""
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"})          # CCM of record
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-CHM-001"})          # delivery service
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    content = client.get(job["download_url"], headers=TESTER).content
    full = openpyxl.load_workbook(io.BytesIO(content), read_only=True)["Full Estimate"]
    header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
    assert "Offering Capability" not in header
    off = header.index("Productised Offering")
    rows = [r[off].value for r in full.iter_rows(min_row=6, max_row=8)]
    assert rows == ["Agentic Workforce", "Contact Center Modernization", "Delivery service · Change management"]
    assert UNRESOLVED not in rows


def test_a_catalogue_decision_re_freezes_the_sub_capabilities_of_editable_lines(client, conn, writer, approved):
    """PLAN.md §43: the Capability filter and the line never disagree. SI-DC-037's narrowing rows
    are put back to PROPOSED (the item inherits its Group's whole set), a line is added, then a
    reviewer approves the narrowing: the editable line's frozen sub-capabilities follow the rail."""
    grant(conn, REVIEWER["X-Dev-User"], "CAPABILITY_MAPPING_REVIEWER", "ADMIN")
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status='PROPOSED' WHERE si_id='SI-DC-037'")
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()["line_id"]
    # drift, as a line frozen before a catalogue decision would show it
    conn.execute("DELETE FROM estimate.estimate_line_capability_attribution WHERE line_id = %s", (line,))
    assert _lines(client, rev)[0]["capability_attribution"] == []
    for link in client.get("/api/mapping/item-links", headers=REVIEWER, params={"si_id": "SI-DC-037", "status": "PROPOSED"}).json()["links"]:
        r = client.post(f"/api/mapping/item-links/SI-DC-037/{link['l4_key']}/decision", headers=REVIEWER, json={"decision": "APPROVE"})
        assert r.status_code == 200, r.text
    rail = {c["sub_cap_id"] for c in conn.execute(
        "SELECT c.sub_cap_id FROM mapping.v_scope_item_capability c JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current WHERE c.si_id = 'SI-DC-037'").fetchall()}
    after = {a["sub_cap_id"] for a in _lines(client, rev)[0]["capability_attribution"]}
    assert after == rail and rail
    assert conn.execute("SELECT count(*) AS n FROM offering.v_line_sync_violations WHERE revision_id = %s", (rev,)).fetchone()["n"] == 0


def test_the_sync_view_names_a_line_that_drifted_and_the_repair_clears_it(client, conn, writer, approved):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-AGF-001"}).json()["line_id"]
    assert conn.execute("SELECT count(*) AS n FROM offering.v_line_sync_violations WHERE revision_id = %s", (rev,)).fetchone()["n"] == 0
    conn.execute("UPDATE offering.estimate_line_resolution SET offering_id = 'OFF-CCM', capability_id = 'OFF-CCM.C05' WHERE line_id = %s", (line,))
    conn.execute("DELETE FROM estimate.estimate_line_capability_attribution WHERE line_id = %s", (line,))
    kinds = {r["violation"] for r in conn.execute("SELECT violation FROM offering.v_line_sync_violations WHERE revision_id = %s", (rev,)).fetchall()}
    assert kinds == {"line offering differs from the mapping of record", "line sub-capabilities differ from the capability catalogue"}
    from app.offering_link import resolver
    assert resolver.repair_editable_revisions(conn)["line_sync_violations_after"] == 0
