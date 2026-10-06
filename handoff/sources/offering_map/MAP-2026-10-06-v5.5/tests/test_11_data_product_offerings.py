"""AC-44..AC-49: Data Modernization (a productised offering) houses 21 data-product offerings; all of them sit under the single
Data Modernization capability and are told apart by their descriptions; traceability holds."""
import pandas as pd, pathlib
from membership import trace, items_for_data_product_offering, items_for_offering
from validate import validate_mapping
D = pathlib.Path(__file__).resolve().parents[1] / "data"
def _dpo(data): o = data["offerings"]; return o[o.offering_level == "DATA_PRODUCT_OFFERING"]
def test_ac44_21_data_product_offerings_under_dmod(data):
    d = _dpo(data)
    assert len(d) == 21 and set(d.parent_offering_id) == {"OFF-DMOD"} and d.offering_name.is_unique
    assert set(d.category) == {"Know Your Customer", "Grow Your Business", "Understand Performance", "Protect Your Business", "Power Your AI", "Foundation"}
    assert "Data Platform Foundation and Setup" in set(d.offering_name)
def test_ac45_one_data_modernization_capability_no_data_product_capabilities(data):
    c = data["capabilities"]; dm = c[c.offering_id == "OFF-DMOD"]
    assert dm[["capability_id", "capability_name"]].values.tolist() == [["OFF-DMOD.C01", "Data Modernization"]]
    assert not set(c.capability_id) & set(_dpo(data).offering_id)                           # no data product is stored as a capability
    assert not c.capability_id.str.startswith("OFF-DMOD-D").any() and not data["links"].capability_id.dropna().str.startswith("OFF-DMOD-D").any()
    # Note: the GTM doc reuses one name - "Campaign Performance Analytics" is a PCE capability AND a DMOD data product. IDs keep them apart.
    assert set(c[c.offering_id != "OFF-DMOD"].offering_id) == {"OFF-FSCP", "OFF-PCE", "OFF-DAO", "OFF-DLP", "OFF-CCM", "OFF-SPOG", "OFF-AGW"}
def test_ac46_every_dmod_item_is_classified_by_a_data_product_offering(data):
    m = data["mapping"]; p = m[(m.status == "PRODUCTISED") & (m.offering_id == "OFF-DMOD")]
    assert len(p) == 45 and p.sub_offering_id.notna().all() and set(p.capability_id) == {"OFF-DMOD.C01"}
    l = data["links"]; dl = l[(l.offering_id == "OFF-DMOD") & (l.link_type == "DELIVERS")]
    assert dl.sub_offering_id.notna().all() and set(dl.capability_id) == {"OFF-DMOD.C01"}
    assert ((l.sub_offering_id.notna()) <= (l.offering_id == "OFF-DMOD")).all()          # sub-offerings only under DMOD
def test_ac47_traceability_chain(data):
    t = trace("SI-DC-027")[0]                                                               # Data Cloud Provisioning & Tenant Setup
    assert t["primary"] and t["offering"] == {"id": "OFF-DMOD", "name": "Data Modernization"}
    assert t["data_product"] == {"id": "OFF-DMOD-D20", "name": "Data Platform Foundation and Setup"}
    assert t["capability"] == {"id": "OFF-DMOD.C01", "name": "Data Modernization"}
    t = trace("SI-DC-050")                                                                  # segment build: DMOD primary, PCE secondary
    assert [(x["offering"]["id"], (x["data_product"] or {}).get("id"), x["capability"]["id"]) for x in t] == \
           [("OFF-DMOD", "OFF-DMOD-D06", "OFF-DMOD.C01"), ("OFF-PCE", None, "OFF-PCE.C01")]
    t = trace("SI-FSC-069")[0]; assert t["offering"]["id"] == "OFF-FSCP" and t["data_product"] is None and t["capability"]["id"] == "OFF-FSCP.C01"
    for sid in data["mapping"][data["mapping"].status == "PRODUCTISED"].si_id:        # every productised item traces to a top-level offering
        assert trace(sid) and all(x["offering"]["id"] in set(data["offerings"][data["offerings"].offering_level == "OFFERING"].offering_id) for x in trace(sid))
def test_ac48_rollup_from_data_product_offering_to_dmod(data):
    under = set().union(*[set(items_for_data_product_offering(o)) for o in _dpo(data).offering_id])
    assert under == set(items_for_offering("OFF-DMOD"))                                     # DMOD membership = union of its data-product offerings
    assert len(items_for_data_product_offering("OFF-DMOD-D20")) == 24
def test_ac49_validator_rules_for_data_product_offerings(data):
    si = data["scope_items"].set_index("si_id").loc["SI-DC-027"].to_dict(); caps = data["capabilities"]
    ok = dict(status="PRODUCTISED", offering_id="OFF-DMOD", sub_offering_id="OFF-DMOD-D20", capability_id="OFF-DMOD.C01")
    assert not validate_mapping(ok, si, caps)
    assert validate_mapping(dict(ok, sub_offering_id=None), si, caps)                       # DMOD needs a data product
    assert validate_mapping(dict(ok, capability_id=None), si, caps)                         # every productised item needs a capability
    assert validate_mapping(dict(ok, capability_id="OFF-PCE.C01"), si, caps)                # capability of another offering
    fsc = data["scope_items"].set_index("si_id").loc["SI-FSC-069"].to_dict()
    assert validate_mapping(dict(status="PRODUCTISED", offering_id="OFF-FSCP", capability_id="OFF-FSCP.C01", sub_offering_id="OFF-DMOD-D20"), fsc, caps)
    for f in ["offering_catalogue_crosswalk.csv", "data_product_draft_crosswalk.csv"]:
        assert (D / f).exists()
    x = pd.read_csv(D / "data_product_draft_crosswalk.csv"); assert len(x) == 21 and x.draft_status.str.startswith("DRAFT").all()
