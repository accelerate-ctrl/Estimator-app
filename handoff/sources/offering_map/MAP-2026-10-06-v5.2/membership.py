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

def not_estimable(links=None, capabilities=None):
    """DERIVED, never stored: productised capabilities with no DELIVERS link. Recomputed from links every time."""
    links = LINKS if links is None else links
    caps = pd.read_csv(Path(__file__).parent / "data" / "capabilities.csv") if capabilities is None else capabilities
    covered = set(links[links.link_type == "DELIVERS"].capability_id.dropna())
    return sorted(set(caps.capability_id) - covered)
