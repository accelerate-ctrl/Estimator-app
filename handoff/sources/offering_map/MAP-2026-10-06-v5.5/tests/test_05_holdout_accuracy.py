"""AC-20..AC-22: blind hold-out accuracy gates (slow: ~5-10 min). Run with: pytest -m slow"""
import pytest, pandas as pd
from autolink import AutoLinker, load
pytestmark = pytest.mark.slow
def _run(mode):
    ref, caps, gaps = load(); links = pd.read_csv(__import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "links.csv")
    links = links.assign(target=links.sub_offering_id.fillna(links.capability_id))
    ok_caps = links[links.link_type == "DELIVERS"].groupby("si_id").target.apply(set).to_dict(); rows = []
    for i in range(len(ref)):
        t = ref.iloc[i]
        train = ref.drop(ref.index[i]) if mode == "known" else ref[(ref.group_name != t.group_name) | (ref.platform != t.platform)]
        o = AutoLinker(train, caps, gaps).link(t.platform, t.group_name, t.template_name, t.description)
        so = o["status"] == t.status and (t.status != "PRODUCTISED" or o["offering_id"] == t.offering_id) and (t.status != "GAP" or o["gap_cluster_id"] == t.gap_cluster_id)
        cap = t.status != "PRODUCTISED" or (o["sub_offering_id"] or o["capability_id"]) in ok_caps.get(t.si_id, set())
        wrong_off = t.status == "PRODUCTISED" and o["status"] == "PRODUCTISED" and o["offering_id"] != t.offering_id
        rows.append(dict(action=o["action"], status_offering_ok=so, full_ok=so and cap, wrong_offering=wrong_off))
    return pd.DataFrame(rows)
@pytest.fixture(scope="module")
def known(): return _run("known")
@pytest.fixture(scope="module")
def newgroup(): return _run("new")
def test_ac20_no_auto_link_to_wrong_offering(known, newgroup):
    for r in (known, newgroup):
        assert not r[(r.action != "REVIEW") & r.wrong_offering].shape[0]
def test_ac21_auto_saved_status_and_offering_precision(known, newgroup):
    assert known[known.action != "REVIEW"].status_offering_ok.mean() >= 0.97
    assert newgroup[newgroup.action != "REVIEW"].status_offering_ok.mean() >= 0.95
def test_ac22_full_auto_link_precision_and_volume(known, newgroup):
    a = known[known.action == "AUTO_LINK"]; assert a.full_ok.mean() >= 0.95
    assert (known.action != "REVIEW").mean() >= 0.35
