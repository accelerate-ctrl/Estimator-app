"""Estimate-line resolver: exactly one offering decision per estimate line.
Precedence: OVERRIDE > HEADER_MATCH > HEADER_ENABLING > OFF_HEADER_CAPABILITY > DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW.
Delivery-service lines are engagement effort under the lead offering; they never count as a capability delivered."""
from pathlib import Path
import pandas as pd
DATA = Path(__file__).parent / "data"
LINKS = pd.read_csv(DATA / "links.csv"); MAP = pd.read_csv(DATA / "mapping.csv").set_index("si_id")
CAPS = pd.read_csv(DATA / "capabilities.csv").set_index("capability_id")
OFFS = pd.read_csv(DATA / "offerings.csv").set_index("offering_id")
RANK = {"H": 1, "M": 2, "L": 3}

UNALLOCATED = "UNALLOCATED"   # attribution when an estimate has no lead offering

def _also_serves(si_id, chosen):
    """Every other offering the item builds a capability for. Recorded on the line; never adds hours."""
    if not si_id: return []
    d = LINKS[(LINKS.si_id == si_id) & (LINKS.link_type == "DELIVERS")]
    return sorted(set(d.offering_id) - {chosen})

def resolve_line(si_id, header_offerings=None, lead_offering=None, override_capability_id=None, override_reason=None):
    """Exactly one offering decision per line (hours attribution) plus also_serves (every other offering the item builds).
    header_offerings and lead_offering are optional: with none, header matching is skipped and lead-attributed
    lines (ENABLING, DELIVERY_SERVICE) go to UNALLOCATED so hours still sum to the estimate total."""
    out = _resolve(si_id, set(header_offerings or ()), lead_offering, override_capability_id, override_reason)
    out.setdefault("sub_offering_id", None)   # data-product offering under Data Modernization, when that is what the line builds
    out["also_serves"] = _also_serves(si_id, out["offering_id"])
    return out

def _resolve(si_id, header_offerings, lead_offering, override_capability_id=None, override_reason=None):
    lead = lead_offering or UNALLOCATED
    if override_capability_id:
        if not override_reason: raise ValueError("override requires a reason")
        if override_capability_id in OFFS.index and OFFS.loc[override_capability_id, "offering_level"] == "DATA_PRODUCT_OFFERING":
            return dict(method="OVERRIDE", offering_id=OFFS.loc[override_capability_id, "parent_offering_id"], capability_id="OFF-DMOD.C01",
                        sub_offering_id=override_capability_id, gap_cluster_id=None)
        return dict(method="OVERRIDE", offering_id=CAPS.loc[override_capability_id, "offering_id"], capability_id=override_capability_id, gap_cluster_id=None)
    if not si_id or si_id not in MAP.index:
        return dict(method="NEW_ROW", offering_id=None, capability_id=None, gap_cluster_id=None)
    d = LINKS[(LINKS.si_id == si_id) & (LINKS.link_type == "DELIVERS")].copy()
    en = LINKS[(LINKS.si_id == si_id) & (LINKS.link_type == "ENABLES") & (LINKS.offering_id.isin(header_offerings))]
    if len(d) and not d.offering_id.isin(header_offerings).any() and len(en):
        # shared foundation (e.g. FSC financial-account model) on an estimate led by another offering it enables
        o = lead_offering if lead_offering in set(en.offering_id) else sorted(en.offering_id)[0]
        return dict(method="HEADER_ENABLING", offering_id=o, capability_id=None, gap_cluster_id=None)
    if len(d):
        d["k"] = [(0 if o in header_offerings else 1, 0 if p else 1, RANK[c]) for o, p, c in d[["offering_id", "is_primary", "confidence"]].values]
        best = d.sort_values("k").iloc[0]
        return dict(method="HEADER_MATCH" if best.offering_id in header_offerings else "OFF_HEADER_CAPABILITY",
                    offering_id=best.offering_id, capability_id=best.capability_id if isinstance(best.capability_id, str) else None,
                    sub_offering_id=best.sub_offering_id if isinstance(best.sub_offering_id, str) else None, gap_cluster_id=None)
    m = MAP.loc[si_id]
    if m.status == "DELIVERY_SERVICE": return dict(method="DELIVERY_SERVICE", offering_id=lead, capability_id=None, gap_cluster_id=None, service_type=m.service_type)
    if m.status == "GAP": return dict(method="NOT_PRODUCTISED", offering_id=None, capability_id=None, gap_cluster_id=m.gap_cluster_id)
    return dict(method="ENABLING", offering_id=lead, capability_id=None, gap_cluster_id=None)
