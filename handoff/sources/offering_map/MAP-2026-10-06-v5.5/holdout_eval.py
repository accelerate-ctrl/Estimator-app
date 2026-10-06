"""Blind hold-out: each reference item is removed from the library and linked as if new."""
import json, sys, pandas as pd
from autolink import AutoLinker, load
ref, caps, gaps = load()
def run(mode):
    rows = []
    for i in range(len(ref)):
        t = ref.iloc[i]
        train = ref.drop(ref.index[i]) if mode == "known_group" else ref[(ref.group_name != t.group_name) | (ref.platform != t.platform)]
        o = AutoLinker(train, caps, gaps).link(t.platform, t.group_name, t.template_name, t.description)
        rows.append(dict(si_id=t.si_id, true_status=t.status, true_offering=t.offering_id, true_capability=t.sub_offering_id if isinstance(t.sub_offering_id, str) else t.capability_id, true_gap=t.gap_cluster_id, **{f"p_{k}": v for k, v in o.items()}))
    r = pd.DataFrame(rows)
    r["status_ok"] = r.true_status == r.p_status
    prod = r.true_status == "PRODUCTISED"
    r["offering_ok"] = ~prod | (r.true_offering == r.p_offering_id)
    r["capability_ok"] = ~prod | (r.true_capability == r.p_sub_offering_id.fillna(r.p_capability_id))
    r["gap_ok"] = (r.true_status != "GAP") | (r.true_gap == r.p_gap_cluster_id)
    r["fully_ok"] = r.status_ok & r.offering_ok & r.capability_ok & r.gap_ok
    a = r[r.p_action == "AUTO_LINK"]
    wrong_off_auto = a[(a.true_status == "PRODUCTISED") & (a.p_status == "PRODUCTISED") & (a.true_offering != a.p_offering_id)]
    s = dict(items=len(r), status_acc=r.status_ok.mean(), offering_acc_productised=r[prod].offering_ok.mean(),
             capability_acc_productised=r[prod].capability_ok.mean(), fully_correct=r.fully_ok.mean(),
             auto_link_share=len(a) / len(r), auto_link_fully_correct=a.fully_ok.mean() if len(a) else None,
             auto_link_status_correct=a.status_ok.mean() if len(a) else None,
             auto_links_with_wrong_offering=len(wrong_off_auto), review_suggestion_fully_correct=r[r.p_action == "REVIEW"].fully_ok.mean())
    r.to_csv(f"holdout_{mode}.csv", index=False)
    return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()}
res = {m: run(m) for m in ["known_group", "new_group"]}
json.dump(res, open("holdout_eval.json", "w"), indent=1); print(json.dumps(res, indent=1))
