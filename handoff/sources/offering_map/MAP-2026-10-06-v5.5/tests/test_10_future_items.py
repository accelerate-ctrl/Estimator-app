"""AC-37..AC-43: items that land on currently not-estimable capabilities, secondary proposals, new platforms."""
import pandas as pd, pathlib
from collections import Counter, defaultdict
import autolink
from autolink import propose_companions, in_stack
from membership import not_estimable
D = pathlib.Path(__file__).resolve().parents[1] / "data"
def test_ac37_not_estimable_is_derived_and_self_clears(data):
    ne = not_estimable(); assert len(ne) == 23 and "OFF-DLP.C03" in ne
    extra = pd.DataFrame([dict(si_id="SI-FSC-999", offering_id="OFF-DLP", sub_offering_id=None, capability_id="OFF-DLP.C03", link_type="DELIVERS", confidence="M", is_primary=1)])
    assert "OFF-DLP.C03" not in not_estimable(pd.concat([data["links"], extra]))     # one link and it is estimable
def test_ac38_first_item_for_empty_capability_goes_to_review(linker):
    for p, g, t, d, cap in [("Financial Services Cloud", "FSC", "Loan Product Catalog & Pricing Configuration", "Configure loan products, pricing tiers and policy rules.", "OFF-DLP.C03"),
                            ("Data Cloud", "Insights", "Credit Risk Scoring Model", "Build credit risk scoring and loss forecasting models on unified borrower data.", "OFF-DMOD-D15")]:
        o = linker.link(p, g, t, d)
        assert (o["sub_offering_id"] or o["capability_id"]) == cap and o["action"] == "REVIEW" and "first scope item" in o["reason"], o
def test_ac39_platform_remediation_routes_to_spog_never_fscp(linker):
    for t, d in [("Org Health Assessment & Technical Debt Review", "Analyse metadata, automation and usage to identify unused fields and technical debt."),
                 ("Legacy Automation Consolidation", "Consolidate overlapping workflow rules and process builders into flows.")]:
        o = linker.link("Financial Services Cloud", "Salesforce Org Setup", t, d)
        assert o["offering_id"] == "OFF-SPOG" and o["action"] == "REVIEW", o
def test_ac40_secondary_offerings_are_proposed_not_saved(linker):
    o = linker.link("Agentforce", "Agentforce", "Onboarding Exception Triage Agent", "Agent that triages onboarding exceptions and routes them for review.")
    assert "OFF-DAO.C07" in [x["capability_id"] for x in o["proposed_secondaries"]]
    o = linker.link("MuleSoft", "API Development", "Core Insurance Policy System API (per API)", "System API exposing policy and claims data from the insurance core.")
    assert "OFF-DMOD-D03" in [x["sub_offering_id"] for x in o["proposed_secondaries"]]
    for x in o["proposed_secondaries"]: assert in_stack(x["offering_id"], "MuleSoft")
def test_ac41_companion_rules_blind_precision(data):
    L = data["links"].assign(t=lambda x: x.sub_offering_id.fillna(x.capability_id)); d = L[L.link_type == "DELIVERS"]
    prim = d[d.is_primary == 1].set_index("si_id").t
    secs = {s: set(g.t) for s, g in d[d.is_primary == 0].groupby("si_id")}
    by = defaultdict(list)
    for s, c in prim.items(): by[c].append(s)
    rules = pd.read_csv(D / "companion_rules.csv"); der = rules[rules.origin == "DERIVED"]
    tp = fp = 0
    for s, c in prim.items():
        others = [x for x in by[c] if x != s]
        for r in der[der.primary_target == c].itertuples():
            k = sum(1 for x in others if r.companion_target in secs.get(x, ()))
            if others and k / len(others) >= 0.5 and k >= 2:
                tp += r.companion_target in secs.get(s, set()); fp += r.companion_target not in secs.get(s, set())
    assert tp + fp > 0 and tp / (tp + fp) >= 0.5
def test_ac42_new_platform_needs_alias_then_is_guarded():
    import importlib
    o = autolink.AutoLinker().link("Tableau", "Dashboards", "Lending Portfolio Dashboard", "Tableau dashboards for lending pipeline.")
    assert o["action"] == "REVIEW" and "not registered" in o["reason"]
    assert not in_stack("OFF-DLP", "Tableau")
    autolink.ALIAS = pd.concat([autolink.ALIAS, pd.DataFrame([dict(gsim_platform="Tableau", platform_id="PLT-TBL")])])
    try:
        assert in_stack("OFF-DLP", "Tableau") and not in_stack("OFF-PCE", "nCino")     # one alias row unlocks the offerings whose stack has Tableau
        o = autolink.AutoLinker().link("Tableau", "Dashboards", "Lending Portfolio Dashboard", "Tableau dashboards for lending pipeline.")
        assert o["action"] == "REVIEW" and "First scope item on this platform" in o["reason"]
    finally:
        importlib.reload(autolink)
def test_ac43_registry_reproduces_current_stack():
    a = pd.read_csv(D / "platform_alias.csv"); s = pd.read_csv(D / "offering_platform_stack.csv"); old = pd.read_csv(D / "offering_tech_stack.csv")
    j = s.merge(a, on="platform_id")[["offering_id", "gsim_platform"]].drop_duplicates()
    assert set(map(tuple, j.values)) == set(map(tuple, old.values)) and len(old) == 31
    reg = pd.read_csv(D / "platform_registry.csv"); assert (reg.in_gsim == 0).sum() == 10
