"""AC-01..AC-06: reference data contract."""
import re
def test_ac01_counts(data):
    assert len(data["scope_items"]) == 387
    assert len(data["offerings"]) == 8
    assert len(data["capabilities"]) == 70
    assert len(data["mapping"]) == 387
    assert len(data["gap_clusters"]) == 6
def test_ac01_productised_offering_names_match_gtm(data):
    assert set(data["offerings"].offering_name) == {
        "Financial Services Customer Platform", "Personalized Customer Engagement", "Digital Account Opening & Onboarding",
        "Digital Lending Platform", "Contact Center Modernization", "Salesforce Platform Optimization & Governance",
        "Agentic Workforce", "Data Modernization"}
def test_ac02_id_formats(data):
    assert data["scope_items"].si_id.str.fullmatch(r"SI-(AGF|CHM|DC|DMG|EXP|FSC|MC|MCN|MS|PERS)-\d{3}").all()
    assert data["offerings"].offering_id.str.fullmatch(r"OFF-[A-Z]+").all()
    assert data["capabilities"].capability_id.str.fullmatch(r"OFF-[A-Z]+\.(C|D)\d{2}").all()
def test_ac02_keys_unique(data):
    assert data["scope_items"].si_id.is_unique and data["mapping"].si_id.is_unique and data["capabilities"].capability_id.is_unique
    assert not data["scope_items"].duplicated(["platform", "group_name", "template_name"]).any()
def test_ac03_every_scope_item_has_exactly_one_mapping_row(data):
    assert set(data["mapping"].si_id) == set(data["scope_items"].si_id)
    assert set(data["mapping"].status) <= {"PRODUCTISED", "ENABLING", "GAP", "DELIVERY_SERVICE"}
def test_ac04_status_field_rules(data):
    m = data["mapping"]
    p = m[m.status == "PRODUCTISED"]; g = m[m.status == "GAP"]; e = m[m.status == "ENABLING"]
    assert p.offering_id.notna().all() and p.capability_id.notna().all() and p.gap_cluster_id.isna().all()
    assert g.gap_cluster_id.notna().all() and g.offering_id.isna().all() and g.capability_id.isna().all()
    assert e.offering_id.isna().all() and e.capability_id.isna().all() and e.gap_cluster_id.isna().all()
    s = m[m.status == "DELIVERY_SERVICE"]
    assert s.service_type.notna().all() and s.offering_id.isna().all() and s.capability_id.isna().all() and s.gap_cluster_id.isna().all()
    assert m[m.status != "DELIVERY_SERVICE"].service_type.isna().all()
def test_ac04b_service_types_valid(data):
    import pandas as pd, pathlib
    st = pd.read_csv(pathlib.Path(__file__).resolve().parents[1] / "data" / "service_types.csv")
    assert set(data["mapping"].service_type.dropna()) <= set(st.service_type)
def test_ac04c_service_items_have_no_links(data):
    s = data["mapping"][data["mapping"].status == "DELIVERY_SERVICE"].si_id
    assert not data["links"].si_id.isin(s).any()
def test_ac05_capability_belongs_to_offering(data):
    caps = data["capabilities"].set_index("capability_id").offering_id
    p = data["mapping"].dropna(subset=["capability_id"])
    assert (p.capability_id.map(caps) == p.offering_id).all()
    assert set(data["gap_clusters"].gap_cluster_id) >= set(data["mapping"].gap_cluster_id.dropna())
def test_ac06_primary_link_consistency(data):
    l = data["links"]; m = data["mapping"]
    prim = l[(l.link_type == "DELIVERS") & (l.is_primary == 1)].set_index("si_id")
    p = m[m.status == "PRODUCTISED"].set_index("si_id")
    assert prim.index.is_unique and set(prim.index) == set(p.index)
    assert (prim.loc[p.index, "capability_id"] == p.capability_id).all()
    assert not l[l.link_type == "DELIVERS"].si_id.isin(m[m.status != "PRODUCTISED"].si_id).any()
    e = m[m.status == "ENABLING"].si_id
    assert set(e) <= set(l[l.link_type == "ENABLES"].si_id)
def test_ac06_low_confidence_primary_limited(data):
    m = data["mapping"]
    assert (m[m.status == "PRODUCTISED"].confidence == "L").sum() <= 5
