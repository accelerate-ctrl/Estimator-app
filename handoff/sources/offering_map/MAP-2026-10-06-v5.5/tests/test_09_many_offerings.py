"""AC-31, AC-33..AC-35: one scope item may serve many offerings."""
import pandas as pd, pathlib
from membership import items_for_offering, offerings_for_item
from resolver import resolve_line
D = pathlib.Path(__file__).resolve().parents[1] / "data"
def test_ac31_membership_uses_every_delivers_link(data):
    l = data["links"]; d = l[l.link_type == "DELIVERS"]
    multi = d.groupby("si_id").offering_id.nunique()
    assert (multi > 1).sum() >= 48                                   # 48+ items build capabilities of 2-3 offerings
    for sid in multi[multi > 1].index:
        for o in set(d[d.si_id == sid].offering_id):
            assert sid in items_for_offering(o), (sid, o)            # listed under every offering, not only the primary
    assert "SI-DC-050" in items_for_offering("OFF-PCE") and "SI-DC-050" in items_for_offering("OFF-DMOD")
    assert offerings_for_item("SI-DC-050") == {"primary": "OFF-DMOD", "all": ["OFF-DMOD", "OFF-PCE"]}
def test_ac33_enabling_membership_is_separate():
    assert "SI-FSC-069" not in items_for_offering("OFF-DAO")          # financial accounts do not BUILD a DAO capability
    assert "SI-FSC-069" in items_for_offering("OFF-DAO", include_enabling=True)
def test_ac34_hours_attributed_once(data):
    m = data["scope_items"].sample(60, random_state=1)
    lines = [(r.si_id, 10.0) for r in m.itertuples()]
    att = {}
    for sid, h in lines:
        r = resolve_line(sid, {"OFF-FSCP", "OFF-PCE"}, "OFF-FSCP"); att[r["offering_id"]] = att.get(r["offering_id"], 0) + h
    assert abs(sum(att.values()) - 10.0 * len(lines)) < 1e-9      # also_serves never adds hours
def test_ac35_final_mapping_consistent(data):
    f = pd.read_csv(D / "final_mapping.csv").set_index("si_id"); m = data["mapping"].set_index("si_id")
    cols = ["status", "offering_id", "sub_offering_id", "capability_id", "gap_cluster_id", "service_type", "confidence"]
    assert (f[cols].fillna("") == m.loc[f.index, cols].fillna("")).all().all()
    l = data["links"]; dl = l[l.link_type == "DELIVERS"].groupby("si_id").offering_id.apply(lambda s: ";".join(sorted(set(s))))
    assert (f.delivers_offerings.dropna() == dl.loc[f.delivers_offerings.dropna().index]).all()
    assert set(f.ruling_id.dropna()) == {"R1-INTEGRATION", "R2-EXPERIENCE-CLOUD", "R3-GTM-SOLD-SERVICE", "R4-GTM-OVERLAP-PRIMARY"}
    assert (f.decision_status == "PENDING_RULING").sum() == 35 and f.rationale.notna().all()
