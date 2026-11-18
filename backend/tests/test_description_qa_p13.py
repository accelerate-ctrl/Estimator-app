"""QA's review of P13 (handoff_v2/qa/refined/REVIEW_P13.md; probe qa_probe_p13.py, cases D1 to D9): the four sentence
patterns found false on some estimates, and the four true facts the paragraphs left out, asserted on QA's inputs.

T1  a build lane is named by its scope role, and the resource that staffs it is said after it;
T2  a person at a full week is full time, not part time;
T3  one person is written as one;
T4  where a line is excluded, the excluded lines are staffed by no rule.
Added: a role chosen on a library line, the gap weeks, the share and the total weekly build load, and why a smaller team
of builders is not enough. Every number of every paragraph is still a fact of the run (`problems`).
"""
import re

import pytest

from conftest import TESTER, make_estimate
from refined_estimates import add_line, calculate
from test_description import entries_of, estimate_of, problems, sentences

FSC, MC, MS = "Financial Services Cloud", "Marketing Cloud", "MuleSoft"
M = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
CASES = {                                                          # QA's probe inputs, copied unchanged
    "D1_two_builders": (M | {"risk": "Low"}, [(MC, "Developer", 960), (FSC, "Consultant", 160)]),
    "D2_held_share_10": (M, [("Data Cloud", "Developer", 330)]),
    "D3_gap_week": (M, [(FSC, "Developer", 200), (FSC, "Consultant", 20)]),
    "D4_multi_mulesoft_cm_da_excluded_high": ({"complexity": "Medium", "risk": "High", "newLogo": True, "location": "Nearshore"},
        [(FSC, "Developer", 200), (FSC, "Consultant", 100), ("Experience Cloud", "Consultant", 60), (MS, "Developer", 90), (MS, "Consultant", 50),
         ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 80), (MC, "Solution Architect", 16)]),
    "D5_cm_cap_high_new_logo": ({"complexity": "High", "risk": "High", "newLogo": True, "location": "Offshore"},
        [(MC, "Developer", 960), ("Change Management", "Change Management Consultant", 2000), ("Data Migration", "Data Architect", 600)]),
    "D6_low_tier": ({"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}, [("Agentforce", "Developer", 80), ("Experience Cloud", "Developer", 79)]),
    "D8_shares_capped": ({"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
        [("Agentforce", "Developer", 2400), ("Data Cloud", "Developer", 2400), (FSC, "Developer", 2400), (FSC, "Consultant", 2400)]),
    "D9_offshore_two_lanes": (M | {"location": "Offshore"}, [(FSC, "Developer", 200), (FSC, "Consultant", 100)]),
}


def _fe(name):
    deal, lines = CASES[name]
    return estimate_of([{"id": f"L{i + 1}", "line_no": i + 1, "platform": p, "role": r, "hours": h} for i, (p, r, h) in enumerate(lines)], deal)


def _text(fe, key):
    return next(e for e in entries_of(fe) if e["key"] == key)["text"]


@pytest.mark.parametrize("name", list(CASES))
def test_every_paragraph_of_qas_cases_is_sound(name):
    fe = _fe(name)
    for e in entries_of(fe):
        assert 2 <= sentences(e["text"]) <= 5, (e["key"], e["text"])
        assert not problems(e, fe), (e["key"], problems(e, fe))
        # T1: "N hours of <role> scope" names a scope role, never the resource
        for role in re.findall(r"hours of ([A-Z][\w ]*?) scope on", e["text"]):
            assert role in ("Developer", "Consultant"), (e["key"], e["text"])
        # T2: a full week is never part time; T3: one person is never "each" or "people"
        assert not re.search(r"part time, 40 hours", e["text"]), e["text"]
        assert not re.search(r"\b1 person works[^.]*a week each\b", e["text"]), e["text"]


def test_t1_a_lane_is_named_by_its_scope_role_and_the_resource_after_it():
    offshore = _fe("D9_offshore_two_lanes")
    titles = [e["title"] for e in entries_of(offshore) if e["key"].startswith("lane:")]
    assert titles == ["Developer (Financial Services Cloud)", "Consultant (Financial Services Cloud)"]
    assert _text(offshore, "lane:Financial Services Cloud|consultant").startswith(
        "It starts from the 100 hours of Consultant scope on Financial Services Cloud, staffed by an Offshore Developer, to be worked")
    nearshore = _fe("D4_multi_mulesoft_cm_da_excluded_high")
    assert "60 hours of Consultant scope on Experience Cloud, staffed by a Nearshore Config Specialist" in _text(nearshore, "lane:Experience Cloud|consultant")
    onshore = _fe("D3_gap_week")
    assert "200 hours of Developer scope on Financial Services Cloud, to be worked" in _text(onshore, "lane:Financial Services Cloud|developer")


def test_t2_a_person_at_a_full_week_works_full_time():
    said = _text(_fe("D6_low_tier"), "lane:Experience Cloud|developer")
    assert "The scope fills one person, who works full time, 40 hours a week for 2 weeks." in said


def test_t3_one_person_is_one():
    said = _text(_fe("D2_held_share_10"), "lane:Data Cloud|developer")
    assert "1 person works full time through Build, at 40 hours a week." in said
    assert "After the last sprint the full-time person stays on at 20 hours a week and the additional person at 10" in said
    two = _text(_fe("D1_two_builders"), "lane:Marketing Cloud|developer")
    assert "2 people work full time through Build, at 40 hours a week each." in two and "they stay on at 40 hours a week together" in two


def test_t4_the_excluded_lines_are_staffed_by_no_rule():
    assert _text(_fe("D4_multi_mulesoft_cm_da_excluded_high"), "build_hours").endswith(
        "the other counted scope lines are staffed by their own rules, and the lines whose role the rules do not count by none.")
    assert _text(_fe("D3_gap_week"), "build_hours").endswith("the other scope lines are staffed by their own rules.")


def test_the_gap_weeks_are_said():
    assert ("one person works part time, 15 hours a week for 11 weeks, with no hours in week 17, the rest of Build."
            in _text(_fe("D1_two_builders"), "lane:Financial Services Cloud|consultant"))
    assert "10 hours a week for 5 weeks, with no hours in week 10, the rest of Build." in _text(_fe("D4_multi_mulesoft_cm_da_excluded_high"), "lane:MuleSoft|consultant")
    assert "with no hours" not in _text(_fe("D3_gap_week"), "lane:Financial Services Cloud|consultant")      # it stops and does not come back


def test_the_shared_roles_say_the_share_and_the_whole_weekly_build_load():
    said = _text(_fe("D1_two_builders"), "shared")
    assert said.startswith("They start from what the build team works in one build week, 95 hours in all, lane by lane: "
                           "Developer (Marketing Cloud) 80 hours; Consultant (Financial Services Cloud) 15 hours.")
    assert ("Here that gives the Project Manager 20 hours (25 % of 95), the Business Analyst Consultant 20 hours (25 % of 95), "
            "the Solution Architect (Marketing Cloud) 20 hours (25 % of 80) and the Solution Architect (Financial Services Cloud) "
            "10 hours (25 % of 15) a week, from week 1 to week 25.") in said


def test_the_builders_say_why_a_smaller_team_is_not_enough():
    assert "330 hours is above the 320 that 1 builder finishes within 4 sprints, so a smaller team is not enough." in _text(_fe("D2_held_share_10"), "builders")
    assert "2,400 hours is above the 960 that 2 builders finish within 6 sprints" in _text(_fe("D8_shares_capped"), "builders")
    assert "smaller team" not in _text(_fe("D3_gap_week"), "builders")               # one builder is the smallest team


def test_d7_a_role_chosen_on_a_library_line_is_said(client, conn, writer):
    """QA's D7: a library Solution Architect item chosen as Developer and adjusted to 400 hours, beside 160 Developer hours."""
    si = conn.execute("SELECT si_id FROM gsim.scope_item WHERE role_name = 'Solution Architect' AND platform_name = %s ORDER BY si_id LIMIT 1",
                      (MC,)).fetchone()["si_id"]
    _est, rev = make_estimate(client, name="D7 chosen role adjusted")
    add_line(client, rev, "Synthetic development work", "Developer", 160, platform=MC)
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si, "role": "Developer"}).json()
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"adjusted_hours": 400}).status_code == 200
    assert calculate(client, rev, settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}).status_code == 200
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]
    said = next(e for e in fe["description"] if e["key"] == "build_hours")["text"]
    assert "On this estimate line 2 counts as Developer, not as its library role Solution Architect." in said
    assert "560 hours" in said                                                         # 160 + 400, the H11 lane
    for e in fe["description"]:
        assert not problems(e, fe), (e["key"], problems(e, fe))
        assert 2 <= sentences(e["text"]) <= 5, (e["key"], e["text"])
