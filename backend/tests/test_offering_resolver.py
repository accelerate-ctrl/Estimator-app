"""AC-B06 / AC-B10 — one offering decision per estimate line, from the mapping of record alone (PLAN.md §43; contract AC-16..AC-19).

OF_RECORD / DELIVERY_SERVICE / NOT_PRODUCTISED / ENABLING / NEW_ROW and also_serves,
the override with its reason, and hours by offering on the results and the workbook.
There is no deal header: whichever rail found the Scope Item, the line carries the same answer.
"""
import io

import openpyxl

from app.offering_link import resolver
from conftest import TESTER, make_estimate, calculate


def test_ac16_the_line_carries_the_item_s_primary_of_record_whatever_the_deal(conn, approved):
    # SI-DC-050 Segment Design & Build: primary DMOD · D06, also delivers PCE · C01
    r = resolver.resolve(conn, "SI-DC-050")
    assert (r["method"], r["gtm_offering_id"], r["sub_offering_id"], r["capability_id"]) == ("OF_RECORD", "OFF-DMOD", "OFF-DMOD-D06", "OFF-DMOD.C01")
    assert r["also_serves"] == ["OFF-PCE"] and r["bucket"] == "OFFERING"


def test_ac17_a_secondary_offering_never_displaces_the_primary(conn, approved):
    r = resolver.resolve(conn, "SI-FSC-013")   # case management: CCM primary, delivered on an FSCP platform
    assert (r["method"], r["gtm_offering_id"], r["capability_id"]) == ("OF_RECORD", "OFF-CCM", "OFF-CCM.C02")


def test_ac18_gap_enabling_delivery_service_and_new_row(conn, approved):
    g = resolver.resolve(conn, "SI-FSC-087")
    assert (g["method"], g["gap_cluster_id"], g["bucket"]) == ("NOT_PRODUCTISED", "GC-FBK", "NOT_PRODUCTISED")
    e = resolver.resolve(conn, "SI-FSC-130")
    assert (e["method"], e["gtm_offering_id"], e["bucket"]) == ("ENABLING", None, "NONE")
    sv = resolver.resolve(conn, "SI-CHM-001")
    assert (sv["method"], sv["gtm_offering_id"], sv["capability_id"], sv["service_type"], sv["bucket"]) == ("DELIVERY_SERVICE", None, None, "CHANGE_MANAGEMENT", "NONE")
    assert sv["also_serves"] == []
    assert resolver.resolve(conn, None)["method"] == "NEW_ROW"


def test_ac32_also_serves_lists_the_other_offerings_without_hours(conn, approved):
    r = resolver.resolve(conn, "SI-DC-050")
    assert r["gtm_offering_id"] == "OFF-DMOD" and r["also_serves"] == ["OFF-PCE"]
    assert resolver.resolve(conn, "SI-CHM-001")["also_serves"] == []


def test_an_unapproved_decision_resolves_new_row(conn):
    # nothing approved: the item's decision is PROPOSED and reaches no line
    assert resolver.resolve(conn, "SI-DC-037")["method"] == "NEW_ROW"


def test_ac19_override_needs_a_reason(conn, approved):
    import pytest
    with pytest.raises(ValueError):
        resolver.resolve(conn, "SI-FSC-013", "OFF-FSCP.C03")
    r = resolver.resolve(conn, "SI-FSC-013", "OFF-FSCP.C03", "advisor service workflow")
    assert r["method"] == "OVERRIDE" and r["gtm_offering_id"] == "OFF-FSCP" and r["capability_id"] == "OFF-FSCP.C03"


# ---------------- through the API ----------------

def test_a_line_override_needs_a_reason_and_can_be_cleared(client, conn, writer, approved):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"}).json()
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"override_capability_id": "OFF-FSCP.C03"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OVERRIDE_NEEDS_REASON"
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                     json={"override_capability_id": "OFF-FSCP.C03", "override_reason": "advisor service workflow"})
    assert r.status_code == 200, r.text
    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert got["offering_resolution"]["method"] == "OVERRIDE" and got["offering_resolution"]["gtm_offering_id"] == "OFF-FSCP"
    assert got["offering_label"].startswith("Overridden to Financial Services Customer Platform · Advisor Workflow Automation")
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_offering_override": True})
    assert r.status_code == 200
    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert (got["offering_resolution"]["method"], got["offering_resolution"]["gtm_offering_id"]) == ("OF_RECORD", "OFF-CCM")
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                     json={"clear_offering_override": True, "override_capability_id": "OFF-FSCP.C03", "override_reason": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OVERRIDE_AMBIGUOUS"


def test_a_custom_line_is_labelled_as_what_it_is(client, writer, approved):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Something new", "platform": "Data Cloud", "group": "Custom", "description": "new work",
        "role": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["offering_resolution"]["method"] == "NEW_ROW"
    assert line["offering_label"] == "Custom · not in the library · no offering"


def test_ac_b10_hours_by_offering_sum_to_the_scope_total_on_results_and_in_the_workbook(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})     # DMOD, Medium 16 → 48
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"})                   # CCM of record
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-130"})                   # enabling
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-087"})                   # gap
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-CHM-001"})                   # delivery service
    client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Custom thing", "platform": "Data Cloud", "group": "Custom", "description": "x",
        "role": "Consultant", "level_1_hours": 5, "level_2_hours": 5, "level_3_hours": 5})
    run = calculate(client, rev, TESTER).json()
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    table = {row["bucket"]: row for row in payload["hours_by_offering"]}
    # the offerings first, then the rows that make the column sum to the total:
    # enabling, delivery services, not productised, not resolved (PLAN.md §43)
    assert set(table) == {"OFF-DMOD", "OFF-CCM", "ENABLING", "DELIVERY_SERVICES", "NOT_PRODUCTISED", "NOT_RESOLVED"}
    assert [row["bucket"] for row in payload["hours_by_offering"]][:2] == ["OFF-DMOD", "OFF-CCM"]
    assert float(table["OFF-DMOD"]["hours"]) == 48                    # SI-DC-037 ×3
    hours = {l["si_id"]: float(l["current_hours"]) for l in payload["lines"] if l["si_id"]}
    assert float(table["ENABLING"]["hours"]) == hours["SI-FSC-130"]
    assert table["ENABLING"]["label"] == "Enabling (platform set-up)"
    assert float(table["DELIVERY_SERVICES"]["hours"]) == hours["SI-CHM-001"]
    assert table["DELIVERY_SERVICES"]["label"] == "Delivery services"
    assert sum(float(r["hours"]) for r in payload["hours_by_offering"]) == float(run["scope_hours"])
    # the line itself says what it is, and what else the item serves
    svc = next(l for l in payload["lines"] if l["si_id"] == "SI-CHM-001")
    assert svc["offering_label"] == "Delivery service · Change management"
    assert svc["offering_resolution"]["service_type"] == "CHANGE_MANAGEMENT" and svc["offering_resolution"]["also_serves"] == []

    # the workbook carries the same table, and the line's resolution in the same words
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    content = client.get(job["download_url"], headers=TESTER).content
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    full = wb["Full Estimate"]
    header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
    col = header.index("Productised Offering")
    cells = [row[col].value for row in full.iter_rows(min_row=6, max_row=11)]
    assert "Data Modernization · Customer 360 Golden Record" in cells
    assert "Delivery service · Change management" in cells
    assert "Custom · not in the library · no offering" in cells
    summary = [(r[0].value, r[1].value) for r in wb["Summary"].iter_rows(min_row=1, max_row=wb["Summary"].max_row)]   # CHANGED 2026-11-18: the Summary is longer than 60 rows now (the workbook's own checks, thirteen checks)
    labels = [k for k, _ in summary]
    assert "Hours by productised offering" in labels
    assert ("Not resolved to an offering", 5.0) in summary
    assert ("Delivery services", hours["SI-CHM-001"]) in summary
    assert "Unallocated (no lead offering)" not in labels


def test_the_same_item_resolves_the_same_whichever_rail_found_it(client, conn, writer, approved):
    """PLAN.md §43: the three rails find Scope Items; the line's answer is the record's."""
    est, rev = make_estimate(client)
    for si in ("SI-DC-037", "SI-FSC-130", "SI-CHM-001"):
        client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si})
    run = calculate(client, rev, TESTER).json()
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    table = {row["bucket"]: row for row in payload["hours_by_offering"]}
    assert set(table) == {"OFF-DMOD", "ENABLING", "DELIVERY_SERVICES"}
    assert sum(float(r["hours"]) for r in payload["hours_by_offering"]) == float(run["scope_hours"])
    assert "deal_offerings" not in payload and "lead_offering_prompt" not in payload
    labels = {l["si_id"]: l["offering_label"] for l in payload["lines"] if l["si_id"]}
    assert labels["SI-CHM-001"] == "Delivery service · Change management"
    assert labels["SI-FSC-130"] == "Enabling · platform set-up"
    # the rails show the same offering the line carries
    rail = conn.execute("SELECT offering_id FROM offering.v_rail WHERE si_id = 'SI-DC-037' AND is_primary").fetchone()["offering_id"]
    assert rail == "OFF-DMOD" == next(l for l in payload["lines"] if l["si_id"] == "SI-DC-037")["offering_resolution"]["offering_id"]
    assert conn.execute("SELECT count(*) AS n FROM offering.v_line_sync_violations WHERE revision_id = %s", (rev,)).fetchone()["n"] == 0
    # the deal-header endpoint is gone
    assert client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"]}).status_code in (404, 405)


def test_an_override_naming_no_capability_is_its_own_error(client, conn, writer, approved):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"}).json()
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                     json={"override_capability_id": "OFF-NOPE.C99", "override_reason": "typo"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_CAPABILITY", r.text
