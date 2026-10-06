"""Mapping validator - run on every insert/update of a scope-item mapping. Returns a list of violations (empty = valid)."""
import pandas as pd
from router import route
ALLOWED = {"Agentforce": {"OFF-AGW"}, "Data Cloud": {"OFF-DMOD", "OFF-PCE", "OFF-AGW"}, "Experience Cloud": {"OFF-DAO"},
           "Financial Services Cloud": {"OFF-FSCP", "OFF-CCM", "OFF-DAO", "OFF-DLP"}, "Marketing Cloud": {"OFF-PCE"},
           "Marketing Cloud Next": {"OFF-PCE"}, "Salesforce Personalization": {"OFF-PCE"},
           "MuleSoft": {"OFF-FSCP", "OFF-DAO", "OFF-SPOG", "OFF-AGW"}, "Change Management": {"OFF-SPOG"}, "Data Migration": set()}
_O = pd.read_csv(__import__("pathlib").Path(__file__).parent / "data" / "offerings.csv")
DPO = _O[_O.offering_level == "DATA_PRODUCT_OFFERING"].set_index("offering_id").parent_offering_id.to_dict()

def validate_mapping(row, scope_item, capabilities):
    """row: dict(status, offering_id, capability_id, gap_cluster_id, override_reason=None); scope_item: dict(platform, group_name, template_name)."""
    row = {k: (None if (x is None or (isinstance(x, float) and pd.isna(x)) or x == "") else x) for k, x in row.items()}
    v = []; caps = capabilities.set_index("capability_id").offering_id
    st = row.get("status")
    if st not in {"PRODUCTISED", "ENABLING", "GAP", "DELIVERY_SERVICE"}: return [f"invalid status {st}"]
    if st == "PRODUCTISED":
        cap, sub, off = row.get("capability_id"), row.get("sub_offering_id"), row.get("offering_id")
        if not off: v.append("productised needs offering_id")
        if not cap: v.append("productised needs a capability")
        elif caps.get(cap) != off: v.append("capability does not belong to offering")
        if off == "OFF-DMOD" and not sub: v.append("Data Modernization items need a data-product offering")
        if off != "OFF-DMOD" and sub: v.append("only Data Modernization items carry a data-product offering")
        if sub and DPO.get(sub) != off: v.append("data-product offering does not sit under this offering")
        if row.get("offering_id") not in ALLOWED.get(scope_item["platform"], set()):
            v.append(f"offering {row.get('offering_id')} not allowed for platform {scope_item['platform']}")
        routed, rule = route(scope_item["platform"], scope_item["group_name"], scope_item["template_name"])
        if routed != row.get("offering_id") and not row.get("override_reason"):
            v.append(f"offering {row.get('offering_id')} disagrees with routing rule {rule} ({routed}); an override reason is required")
    if st == "GAP" and (not row.get("gap_cluster_id") or row.get("offering_id")): v.append("gap needs gap_cluster_id and no offering")
    if st == "DELIVERY_SERVICE" and (not row.get("service_type") or row.get("offering_id") or row.get("capability_id") or row.get("gap_cluster_id")):
        v.append("delivery service needs service_type and no offering, capability or gap")
    if st != "DELIVERY_SERVICE" and row.get("service_type"): v.append("service_type only allowed on delivery services")
    if st != "PRODUCTISED" and row.get("sub_offering_id"): v.append("only productised items carry a data-product offering")
    if st == "ENABLING" and (row.get("capability_id") or row.get("gap_cluster_id")): v.append("enabling must not carry capability or gap")
    return v
