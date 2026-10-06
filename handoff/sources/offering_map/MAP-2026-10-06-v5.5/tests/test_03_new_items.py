"""AC-11..AC-15: linking brand-new scope items.
Change log: 2026-10-06 N10 (tenant migration assessment) re-labelled PRODUCTISED -> DELIVERY_SERVICE when the delivery-service status was introduced;
N28/N29 re-labelled GAP -> DELIVERY_SERVICE for the same reason. N31-N35 added before the linker was run on them."""
import math
def _forbidden(v): return [f for f in str(v).split("|") if f and f != "nan"]
def test_ac11_expected_outcome_for_new_items(data, linker):
    fails = []
    for r in data["new_item_cases"].itertuples():
        o = linker.link(r.platform, r.group, r.template, r.description)
        if r.expected_status == "REVIEW":
            ok = o["action"] == "REVIEW"
        else:
            ok = o["status"] == r.expected_status and (r.expected_status != "PRODUCTISED" or o["offering_id"] == r.expected_offering)
        if not ok: fails.append((r.case_id, r.expected_status, r.expected_offering, o["status"], o["offering_id"], o["action"]))
    assert not fails, fails
def test_ac12_forbidden_offerings_never_returned(data, linker):
    for r in data["new_item_cases"].itertuples():
        o = linker.link(r.platform, r.group, r.template, r.description)
        assert o["offering_id"] not in _forbidden(r.forbidden_offerings), (r.case_id, o)
def test_ac13_unknown_platform_goes_to_review(linker):
    o = linker.link("Tableau", "Dashboards", "Executive Dashboard", "Build a Tableau dashboard")
    assert o["action"] == "REVIEW" and o["offering_id"] is None
def test_ac14_deterministic(data, linker):
    r = data["new_item_cases"].iloc[0]
    assert linker.link(r.platform, r.group, r.template, r.description) == linker.link(r.platform, r.group, r.template, r.description)
def test_ac15_output_contract(data, linker):
    for r in data["new_item_cases"].itertuples():
        o = linker.link(r.platform, r.group, r.template, r.description)
        assert set(o) >= {"status", "offering_id", "capability_id", "sub_offering_id", "gap_cluster_id", "service_type", "rule_id", "confidence", "action", "reason"}
        assert 0.0 <= o["confidence"] <= 1.0
        assert o["action"] in {"AUTO_LINK", "AUTO_OFFERING_CONFIRM_CAPABILITY", "REVIEW"}
        if o["status"] == "PRODUCTISED" and o["action"] != "REVIEW":
            if o["offering_id"] == "OFF-DMOD": assert o["capability_id"] == "OFF-DMOD.C01" and o["sub_offering_id"].startswith("OFF-DMOD-D")
            else: assert o["sub_offering_id"] is None and o["capability_id"].startswith(o["offering_id"] + ".")
        if o["status"] == "GAP": assert o["offering_id"] is None and o["gap_cluster_id"]
        if o["status"] == "DELIVERY_SERVICE": assert o["offering_id"] is None and o["capability_id"] is None and o["service_type"]
