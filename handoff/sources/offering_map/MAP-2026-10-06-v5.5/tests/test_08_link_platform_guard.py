"""AC-28: every link (primary or secondary, DELIVERS or ENABLES) must sit inside the offering's GTM tech stack."""
import pandas as pd, pathlib
def test_ac28_every_link_inside_offering_tech_stack(data):
    ts = pd.read_csv(pathlib.Path(__file__).resolve().parents[1] / "data" / "offering_tech_stack.csv")
    assert len(ts) == 31 and not ts.duplicated().any()
    assert {("OFF-PCE", "Marketing Cloud Next"), ("OFF-PCE", "Salesforce Personalization")} <= set(map(tuple, ts.values))
    stack = {o: set(g.gsim_platform) for o, g in ts.groupby("offering_id")}
    x = data["links"].merge(data["scope_items"][["si_id", "platform"]], on="si_id")
    x = x[~x.platform.isin(["Change Management", "Data Migration"])]   # GSIM practice labels, not technologies
    bad = x[[p not in stack.get(o, set()) for p, o in x[["platform", "offering_id"]].values]]
    assert bad.empty, bad[["si_id", "platform", "offering_id", "capability_id"]].values.tolist()
