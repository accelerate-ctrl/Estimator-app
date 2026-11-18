"""P13 fix check: read the descriptions written by qa_probe_p13.py (QA_OUT) and test the four defects of REVIEW_P13.md (T1-T4)
and the four observations. A FAIL on an observation means the addition is not there, not that a sentence is false.

    python p13_text_check.py <QA_OUT>
"""
import json, re, sys
from pathlib import Path
D = Path(sys.argv[1]); res = []
def entries(name):
    return {e["key"]: e for e in json.load(open(D / f"{name}_mv.json"))["full_estimate"]["description"]}
def every_text(name):
    return " ".join(e["text"] for e in entries(name).values())
def check(ok, what, detail=""):
    res.append(ok); print(f"  {'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f"  [{str(detail)[:400]}]"))
print("defects")
e9 = entries("D9_offshore_two_lanes"); cons = e9["lane:Financial Services Cloud|consultant"]["text"]
check("Offshore Developer scope" not in cons and "Consultant scope" in cons, "T1 a Consultant lane is described as Consultant scope (Offshore)", cons)
check("Offshore Developer (Financial Services Cloud) 200 hours; Offshore Developer (Financial Services Cloud) 100 hours" not in e9["build_hours"]["text"],
      "T1 two lanes of one platform are not listed under one name", e9["build_hours"]["text"])
e4 = entries("D4_multi_mulesoft_cm_da_excluded_high")
check(not any("Nearshore Config Specialist scope" in e["text"] for e in e4.values()), "T1 no 'Nearshore Config Specialist scope' (Nearshore)")
t6 = entries("D6_low_tier")["lane:Experience Cloud|developer"]["text"]
check(not re.search(r"part time, 40 hours a week", t6), "T2 a person staffed 40 hours a week is not called part time", t6)
for n in ("D2_held_share_10", "D7_chosen_role_adjusted"):
    t = every_text(n)
    check("1 person works full time through Build, at 40 hours a week each" not in t, f"T3 {n}: no '1 person … each'")
    check(not re.search(r"full-time people stay on", t) or not re.search(r"1 person works full time", t), f"T3 {n}: no 'full-time people' for one person",
          re.findall(r"[^.]*full-time people[^.]*\.", t))
check("the other scope lines are staffed by their own rules" not in entries("D4_multi_mulesoft_cm_da_excluded_high")["build_hours"]["text"],
      "T4 no 'the other scope lines are staffed by their own rules' where a line is excluded")
all_texts = {n.stem[:-3]: every_text(n.stem[:-3]) for n in D.glob("*_mv.json")}
bad = [(n, m) for n, t in all_texts.items() for m in re.findall(r"[^.]*\b1 (?:people|builders work)\b[^.]*\.", t)]
check(not bad, "no '1 people' or '1 builders' anywhere", bad)
print("observations (additions)")
t7 = every_text("D7_chosen_role_adjusted")
check(re.search(r"Solution Architect", entries("D7_chosen_role_adjusted")["build_hours"]["text"] + entries("D7_chosen_role_adjusted")["lane:Marketing Cloud|developer"]["text"]) is not None,
      "O1 the chosen role of a library line is said (its library role named where the hours enter the build)", entries("D7_chosen_role_adjusted")["build_hours"]["text"])
t1 = entries("D1_two_builders")["lane:Financial Services Cloud|consultant"]["text"]
check("week 17" in t1, "O2 the gap week (week 17) of D1's Consultant lane is stated", t1)
sh = entries("D3_gap_week")["shared"]["text"]
check("25 %" in sh and "40 hours" in sh, "O3 the shared-roles paragraph gives the share (25 %) and the weekly build load (40)", sh)
b2 = entries("D2_held_share_10")["builders"]["text"]
check("320" in b2, "O4 the builders paragraph says why one builder is not enough (330 > 320)", b2)
print(f"P13 text check: {sum(res)} of {len(res)} passed")
