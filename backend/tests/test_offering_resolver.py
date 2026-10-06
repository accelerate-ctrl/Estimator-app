"""AC-B06 / AC-B10 — one offering decision per estimate line (contract AC-16..AC-19).

HEADER_MATCH / HEADER_ENABLING / OFF_HEADER_CAPABILITY / DELIVERY_SERVICE /
NOT_PRODUCTISED / ENABLING / NEW_ROW, the UNALLOCATED bucket and also_serves
(PLAN.md §32.4), the override with its reason, the deal's offerings re-resolving editable revisions
only, and hours by offering on the results and the workbook.
"""
import io

import openpyxl

from app.offering_link import resolver
from conftest import TESTER, make_estimate


def test_ac16_header_match_prefers_the_deal_s_offering(conn, approved):
    # SI-DC-050 Segment Design & Build: primary DMOD · D06, also delivers PCE · C01
    r = resolver.resolve(conn, "SI-DC-050", {"OFF-PCE"}, "OFF-PCE")
    assert (r["method"], r["gtm_offering_id"], r["capability_id"]) == ("HEADER_MATCH", "OFF-PCE", "OFF-PCE.C01")
    r = resolver.resolve(conn, "SI-DC-050", {"OFF-DMOD"}, "OFF-DMOD")
    assert (r["method"], r["gtm_offering_id"], r["sub_offering_id"], r["capability_id"]) == ("HEADER_MATCH", "OFF-DMOD", "OFF-DMOD-D06", "OFF-DMOD.C01")


def test_ac17_off_header_uses_the_primary(conn, approved):
    r = resolver.resolve(conn, "SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP")   # case management on an FSCP-headed deal
    assert (r["method"], r["gtm_offering_id"], r["capability_id"]) == ("OFF_HEADER_CAPABILITY", "OFF-CCM", "OFF-CCM.C02")
    r = resolver.resolve(conn, "SI-FSC-013", set(), None)                 # no deal offerings at all
    assert (r["method"], r["gtm_offering_id"]) == ("OFF_HEADER_CAPABILITY", "OFF-CCM")


def test_ac18_gap_enabling_and_new_row(conn, approved):
    assert resolver.resolve(conn, "SI-FSC-087", {"OFF-FSCP"}, "OFF-FSCP")["method"] == "NOT_PRODUCTISED"
    assert resolver.resolve(conn, "SI-FSC-087", {"OFF-FSCP"}, "OFF-FSCP")["gap_cluster_id"] == "GC-FBK"
    e = resolver.resolve(conn, "SI-FSC-130", {"OFF-FSCP"}, "OFF-FSCP")
    assert e["method"] == "ENABLING" and e["gtm_offering_id"] == "OFF-FSCP" and e["bucket"] == "OFFERING"
    assert resolver.resolve(conn, None, {"OFF-FSCP"}, "OFF-FSCP")["method"] == "NEW_ROW"


def test_ac18_a_delivery_service_resolves_under_the_lead_with_its_type(conn, approved):
    sv = resolver.resolve(conn, "SI-CHM-001", {"OFF-FSCP"}, "OFF-FSCP")
    assert (sv["method"], sv["gtm_offering_id"], sv["capability_id"], sv["service_type"]) == ("DELIVERY_SERVICE", "OFF-FSCP", None, "CHANGE_MANAGEMENT")
    assert sv["bucket"] == "OFFERING" and sv["also_serves"] == []


def test_ac18b_without_a_lead_the_lead_attributed_lines_go_to_unallocated(conn, approved):
    e = resolver.resolve(conn, "SI-FSC-130", set(), None)
    assert e["method"] == "ENABLING" and e["gtm_offering_id"] is None and e["bucket"] == "UNALLOCATED"
    sv = resolver.resolve(conn, "SI-CHM-001", set(), None)
    assert sv["method"] == "DELIVERY_SERVICE" and sv["gtm_offering_id"] is None and sv["bucket"] == "UNALLOCATED"
    p = resolver.resolve(conn, "SI-FSC-013", set(), None)
    assert p["method"] == "OFF_HEADER_CAPABILITY" and p["gtm_offering_id"] == "OFF-CCM" and p["bucket"] == "OFFERING"
    g = resolver.resolve(conn, "SI-FSC-087", set(), None)
    assert g["bucket"] == "NOT_PRODUCTISED"


def test_ac16b_a_shared_foundation_is_attributed_to_the_header_it_enables(conn, approved):
    # financial accounts (FSCP.C01) on an account-opening estimate: delivers for
    # no header offering, enables DAO which is one
    r = resolver.resolve(conn, "SI-FSC-069", {"OFF-DAO"}, "OFF-DAO")
    assert (r["method"], r["gtm_offering_id"], r["capability_id"]) == ("HEADER_ENABLING", "OFF-DAO", None)
    r = resolver.resolve(conn, "SI-FSC-069", {"OFF-DAO", "OFF-DLP"}, "OFF-DLP")
    assert (r["method"], r["gtm_offering_id"]) == ("HEADER_ENABLING", "OFF-DLP")      # the lead when it is among them
    r = resolver.resolve(conn, "SI-FSC-069", {"OFF-FSCP"}, "OFF-FSCP")
    assert r["method"] == "HEADER_MATCH" and r["capability_id"] == "OFF-FSCP.C01"
    r = resolver.resolve(conn, "SI-FSC-069", {"OFF-CCM"}, "OFF-CCM")                  # enables nothing on this deal
    assert r["method"] == "OFF_HEADER_CAPABILITY" and r["gtm_offering_id"] == "OFF-FSCP"


def test_ac32_also_serves_lists_the_other_offerings_without_hours(conn, approved):
    r = resolver.resolve(conn, "SI-DC-050", {"OFF-PCE"}, "OFF-PCE")
    assert r["gtm_offering_id"] == "OFF-PCE" and r["also_serves"] == ["OFF-DMOD"]
    r = resolver.resolve(conn, "SI-DC-050", {"OFF-DMOD"}, "OFF-DMOD")
    assert r["also_serves"] == ["OFF-PCE"]
    assert resolver.resolve(conn, "SI-CHM-001", {"OFF-FSCP"}, "OFF-FSCP")["also_serves"] == []


def test_an_unapproved_decision_resolves_new_row(conn):
    # nothing approved: the item's decision is PROPOSED and reaches no line
    assert resolver.resolve(conn, "SI-DC-037", set(), None)["method"] == "NEW_ROW"


def test_ac19_override_needs_a_reason(conn, approved):
    import pytest
    with pytest.raises(ValueError):
        resolver.resolve(conn, "SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP", "OFF-FSCP.C03")
    r = resolver.resolve(conn, "SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP", "OFF-FSCP.C03", "advisor service workflow")
    assert r["method"] == "OVERRIDE" and r["gtm_offering_id"] == "OFF-FSCP" and r["capability_id"] == "OFF-FSCP.C03"


# ---------------- through the API ----------------

def test_the_deal_s_offerings_re_resolve_editable_lines_and_leave_frozen_ones(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-050"})   # DMOD primary, also PCE
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-130"})  # enabling
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    assert lines[0]["offering_resolution"]["method"] == "OFF_HEADER_CAPABILITY" and lines[0]["offering_resolution"]["gtm_offering_id"] == "OFF-DMOD"
    assert lines[1]["offering_resolution"]["method"] == "ENABLING" and lines[1]["offering_resolution"]["gtm_offering_id"] is None
    assert lines[1]["offering_label"] == "Enabling · no lead offering set on this deal"

    r = client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-PCE"], "lead_offering_id": "OFF-PCE"})
    assert r.status_code == 200 and r.json()["lines_re_resolved"] == 2
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    assert (lines[0]["offering_resolution"]["method"], lines[0]["offering_resolution"]["gtm_offering_id"]) == ("HEADER_MATCH", "OFF-PCE")
    assert lines[0]["offering_label"] == "Personalized Customer Engagement · Customer Segmentation"
    assert lines[1]["offering_resolution"]["gtm_offering_id"] == "OFF-PCE"
    assert lines[1]["offering_label"] == "Enabling · set-up for Personalized Customer Engagement"
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert [d["offering_id"] for d in payload["deal_offerings"]] == ["OFF-PCE"] and payload["deal_offerings"][0]["is_lead"]

    # freeze: a new revision supersedes this one; the header changes again; revision 1 does not move
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    assert frozen[0]["offering_resolution"]["gtm_offering_id"] == "OFF-PCE"
    live = client.get(f"/api/revisions/{rev2['revision_id']}", headers=TESTER).json()["lines"]
    assert live[0]["offering_resolution"]["gtm_offering_id"] == "OFF-DMOD" and live[0]["offering_resolution"]["method"] == "HEADER_MATCH"

    r = client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-NOPE"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_OFFERING"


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
    # the deal's offerings changing does not touch an override
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-CCM"], "lead_offering_id": "OFF-CCM"})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["offering_resolution"]["method"] == "OVERRIDE"
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_offering_override": True})
    assert r.status_code == 200
    got = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert (got["offering_resolution"]["method"], got["offering_resolution"]["gtm_offering_id"]) == ("HEADER_MATCH", "OFF-CCM")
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
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})     # DMOD, Medium 16 → 48
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"})                   # CCM off-header
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-130"})                   # enabling → lead DMOD
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-087"})                   # gap
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-CHM-001"})                   # delivery service → under the lead
    client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Custom thing", "platform": "Data Cloud", "group": "Custom", "description": "x",
        "role": "Consultant", "level_1_hours": 5, "level_2_hours": 5, "level_3_hours": 5})
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    table = {row["bucket"]: row for row in payload["hours_by_offering"]}
    # the offerings first, then the rows that make the column sum to the total:
    # enabling (named for the lead), delivery services (under the lead), not
    # productised, not resolved — and no Unallocated row while a lead is set
    assert set(table) == {"OFF-DMOD", "OFF-CCM", "ENABLING", "DELIVERY_SERVICES", "NOT_PRODUCTISED", "NOT_RESOLVED"}
    assert [row["bucket"] for row in payload["hours_by_offering"]][:2] == ["OFF-DMOD", "OFF-CCM"]
    assert float(table["OFF-DMOD"]["hours"]) == 48                    # SI-DC-037 ×3
    hours = {l["si_id"]: float(l["current_hours"]) for l in payload["lines"] if l["si_id"]}
    assert float(table["ENABLING"]["hours"]) == hours["SI-FSC-130"]
    assert table["ENABLING"]["label"] == "Enabling (platform set-up for Data Modernization)"
    assert float(table["DELIVERY_SERVICES"]["hours"]) == hours["SI-CHM-001"]
    assert table["DELIVERY_SERVICES"]["label"] == "Delivery services (under Data Modernization)"
    assert table["OFF-CCM"]["off_header_lines"] == 1
    assert sum(float(r["hours"]) for r in payload["hours_by_offering"]) == float(run["scope_hours"])
    # the line itself says what it is, and what else the item serves
    svc = next(l for l in payload["lines"] if l["si_id"] == "SI-CHM-001")
    assert svc["offering_label"] == "Delivery service · Change management · under Data Modernization"
    assert svc["offering_resolution"]["service_type"] == "CHANGE_MANAGEMENT" and svc["offering_resolution"]["also_serves"] == []

    # the workbook carries the same table, and the line's resolution in the same words
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    content = client.get(job["download_url"], headers=TESTER).content
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
    full = wb["Full Estimate"]
    header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
    col = header.index("Offering on this deal")
    cells = [row[col].value for row in full.iter_rows(min_row=6, max_row=11)]
    assert "Data Modernization · Customer 360 Golden Record" in cells
    assert "Delivery service · Change management · under Data Modernization" in cells
    assert "Custom · not in the library · no offering" in cells
    summary = [(r[0].value, r[1].value) for r in wb["Summary"].iter_rows(min_row=1, max_row=60)]
    labels = [k for k, _ in summary]
    assert "Hours by productised offering" in labels
    assert ("Not resolved to an offering", 5.0) in summary
    assert ("Delivery services (under Data Modernization)", hours["SI-CHM-001"]) in summary
    assert "Unallocated (no lead offering)" not in labels


def test_ac_m07_without_a_lead_the_unallocated_row_appears_and_the_column_still_sums(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-130"})                   # enabling, no lead
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-CHM-001"})                   # delivery service, no lead
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    table = {row["bucket"]: row for row in payload["hours_by_offering"]}
    assert set(table) == {"OFF-DMOD", "UNALLOCATED"}
    hours = {l["si_id"]: float(l["current_hours"]) for l in payload["lines"] if l["si_id"]}
    assert float(table["UNALLOCATED"]["hours"]) == hours["SI-FSC-130"] + hours["SI-CHM-001"]
    assert table["UNALLOCATED"]["label"] == "Unallocated (no lead offering)" and table["UNALLOCATED"]["lines"] == 2
    assert sum(float(r["hours"]) for r in payload["hours_by_offering"]) == float(run["scope_hours"])
    assert payload["lead_offering_prompt"] is True
    labels = {l["si_id"]: l["offering_label"] for l in payload["lines"] if l["si_id"]}
    assert labels["SI-CHM-001"] == "Delivery service · Change management · unallocated (no lead offering)"
    assert labels["SI-FSC-130"] == "Enabling · no lead offering set on this deal"
    # setting the lead moves both rows under it; the prompt goes away
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD"], "lead_offering_id": "OFF-DMOD"})
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert {row["bucket"] for row in payload["hours_by_offering"]} == {"OFF-DMOD", "ENABLING", "DELIVERY_SERVICES"}
    assert payload["lead_offering_prompt"] is False


def test_an_override_naming_no_capability_is_its_own_error(client, conn, writer, approved):
    est, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-013"}).json()
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                     json={"override_capability_id": "OFF-NOPE.C99", "override_reason": "typo"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_CAPABILITY", r.text


def test_saving_the_deal_offerings_again_keeps_when_each_was_added(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-DMOD", "OFF-CCM"], "lead_offering_id": "OFF-DMOD"})
    first = {o["offering_id"]: o["added_at"] for o in client.get(f"/api/estimates/{est}/offerings", headers=TESTER).json()["offerings"]}
    conn.execute("UPDATE offering.estimate_deal_offering SET added_at = added_at - interval '1 day' WHERE estimate_id = %s", (est,))
    aged = {o["offering_id"]: o["added_at"] for o in client.get(f"/api/estimates/{est}/offerings", headers=TESTER).json()["offerings"]}
    assert aged["OFF-DMOD"] != first["OFF-DMOD"]
    # the lead moves and one offering is dropped; the rows that stay keep their provenance
    r = client.put(f"/api/estimates/{est}/offerings", headers=TESTER, json={"offering_ids": ["OFF-CCM", "OFF-FSCP"], "lead_offering_id": "OFF-CCM"})
    assert r.status_code == 200, r.text
    after = {o["offering_id"]: o for o in r.json()["offerings"]}
    assert set(after) == {"OFF-CCM", "OFF-FSCP"} and after["OFF-CCM"]["is_lead"] and not after["OFF-FSCP"]["is_lead"]
    assert after["OFF-CCM"]["added_at"] == aged["OFF-CCM"] and after["OFF-FSCP"]["added_at"] != aged["OFF-CCM"]
