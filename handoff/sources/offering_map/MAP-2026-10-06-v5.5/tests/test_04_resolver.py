"""AC-16..AC-19: estimate-line resolution."""
import pytest
from resolver import resolve_line
def test_ac16_header_match_prefers_header_offering():
    r = resolve_line("SI-DC-050", {"OFF-PCE"}, "OFF-PCE")   # segment build: primary DMOD, secondary PCE
    assert r["method"] == "HEADER_MATCH" and r["offering_id"] == "OFF-PCE" and r["capability_id"] == "OFF-PCE.C01"
    r = resolve_line("SI-DC-050", {"OFF-DMOD"}, "OFF-DMOD")
    assert r["offering_id"] == "OFF-DMOD" and r["capability_id"] == "OFF-DMOD.C01" and r["sub_offering_id"] == "OFF-DMOD-D06"
def test_ac16b_shared_foundation_attributed_to_header():
    r = resolve_line("SI-FSC-069", {"OFF-DAO"}, "OFF-DAO")   # financial accounts on an account-opening estimate
    assert r["method"] == "HEADER_ENABLING" and r["offering_id"] == "OFF-DAO" and r["capability_id"] is None
    r = resolve_line("SI-FSC-069", {"OFF-FSCP"}, "OFF-FSCP")
    assert r["method"] == "HEADER_MATCH" and r["capability_id"] == "OFF-FSCP.C01"
def test_ac17_off_header_uses_primary():
    r = resolve_line("SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP")   # case management on an FSCP-headed estimate
    assert r["method"] == "OFF_HEADER_CAPABILITY" and r["offering_id"] == "OFF-CCM"
def test_ac18_gap_enabling_new_row():
    assert resolve_line("SI-FSC-087", {"OFF-FSCP"}, "OFF-FSCP")["method"] == "NOT_PRODUCTISED"
    sv = resolve_line("SI-CHM-001", {"OFF-FSCP"}, "OFF-FSCP")
    assert sv["method"] == "DELIVERY_SERVICE" and sv["offering_id"] == "OFF-FSCP" and sv["capability_id"] is None and sv["service_type"] == "CHANGE_MANAGEMENT"
    e = resolve_line("SI-FSC-130", {"OFF-FSCP"}, "OFF-FSCP"); assert e["method"] == "ENABLING" and e["offering_id"] == "OFF-FSCP"
    assert resolve_line(None, {"OFF-FSCP"}, "OFF-FSCP")["method"] == "NEW_ROW"
def test_ac18b_no_lead_offering_goes_to_unallocated():
    assert resolve_line("SI-FSC-130")["offering_id"] == "UNALLOCATED"                     # enabling, no header
    sv = resolve_line("SI-CHM-001"); assert sv["method"] == "DELIVERY_SERVICE" and sv["offering_id"] == "UNALLOCATED"
    p = resolve_line("SI-FSC-013"); assert p["method"] == "OFF_HEADER_CAPABILITY" and p["offering_id"] == "OFF-CCM"
def test_ac32_also_serves_lists_other_offerings_without_hours():
    r = resolve_line("SI-DC-050", {"OFF-PCE"}, "OFF-PCE")
    assert r["offering_id"] == "OFF-PCE" and r["also_serves"] == ["OFF-DMOD"]
    assert resolve_line("SI-CHM-001", {"OFF-FSCP"}, "OFF-FSCP")["also_serves"] == []
def test_ac19_override_needs_reason():
    with pytest.raises(ValueError): resolve_line("SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP", "OFF-FSCP.C03")
    r = resolve_line("SI-FSC-013", {"OFF-FSCP"}, "OFF-FSCP", "OFF-FSCP.C03", "advisor service workflow")
    assert r["method"] == "OVERRIDE" and r["offering_id"] == "OFF-FSCP"
