"""Offering membership: one scope item may serve many offerings.
An item belongs to EVERY offering it has a DELIVERS link to (primary or secondary). The primary link is a default
for estimate-line attribution and a sort order only - never a membership rule."""
from pathlib import Path
import pandas as pd
LINKS = pd.read_csv(Path(__file__).parent / "data" / "links.csv")
def items_for_offering(offering_id, include_enabling=False):
    types = {"DELIVERS", "ENABLES"} if include_enabling else {"DELIVERS"}
    d = LINKS[(LINKS.offering_id == offering_id) & LINKS.link_type.isin(types)]
    return sorted(set(d.si_id))
def offerings_for_item(si_id):
    d = LINKS[(LINKS.si_id == si_id) & (LINKS.link_type == "DELIVERS")]
    return dict(primary=(d[d.is_primary == 1].offering_id.tolist() or [None])[0], all=sorted(set(d.offering_id)))

OFFERINGS = pd.read_csv(Path(__file__).parent / "data" / "offerings.csv")
def items_for_data_product_offering(sub_offering_id):
    """Scope items classified under a data-product offering of Data Modernization (primary or secondary)."""
    d = LINKS[(LINKS.sub_offering_id == sub_offering_id) & (LINKS.link_type == "DELIVERS")]
    return sorted(set(d.si_id))

def trace(si_id):
    """Traceability for one scope item, primary first: productised offering, data-product offering (Data Modernization only)
    and capability. e.g. SI-DC-027 -> Data Modernization > Data Platform Foundation and Setup, capability Data Modernization."""
    names = OFFERINGS.set_index("offering_id").offering_name.to_dict()
    d = LINKS[(LINKS.si_id == si_id) & (LINKS.link_type == "DELIVERS")].sort_values("is_primary", ascending=False)
    out = []
    caps = pd.read_csv(Path(__file__).parent / "data" / "capabilities.csv").set_index("capability_id").capability_name.to_dict()
    for r in d.itertuples():
        out.append(dict(primary=bool(r.is_primary), offering=dict(id=r.offering_id, name=names[r.offering_id]),
                        data_product=(dict(id=r.sub_offering_id, name=names[r.sub_offering_id]) if isinstance(r.sub_offering_id, str) else None),
                        capability=dict(id=r.capability_id, name=caps[r.capability_id])))
    return out

def not_estimable(links=None):
    """DERIVED, never stored: GTM capabilities and data-product offerings with no DELIVERS link."""
    links = LINKS if links is None else links
    caps = pd.read_csv(Path(__file__).parent / "data" / "capabilities.csv")
    dpo = OFFERINGS[OFFERINGS.offering_level == "DATA_PRODUCT_OFFERING"].offering_id
    d = links[links.link_type == "DELIVERS"]
    covered = set(d.capability_id.dropna()) | set(d.sub_offering_id.dropna())
    return sorted((set(caps.capability_id) | set(dpo)) - covered)
