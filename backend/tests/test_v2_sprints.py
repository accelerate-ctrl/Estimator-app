"""The Build phase cut into sprints for the staffing plan's header (PLAN.md §50): the rule set's
sprint length decides the boundaries, never the screen."""
from app.modules.full_estimate import sprints_of

PHASES = [{"key": "pre", "weeks": 1, "start_week": 1, "end_week": 1},
          {"key": "build", "weeks": 6, "start_week": 5, "end_week": 10},
          {"key": "uat", "weeks": 2, "start_week": 11, "end_week": 12}]


def params(length):
    return {"time": {"sprintLengthWeeks": length, "hoursPerFteWeek": 40}}


def test_sprints_follow_the_rule_sets_sprint_length():
    assert [(s["label"], s["start_week"], s["end_week"], s["weeks"]) for s in sprints_of(PHASES, params(2))] == \
        [("Sprint 1", 5, 6, 2), ("Sprint 2", 7, 8, 2), ("Sprint 3", 9, 10, 2)]
    assert [(s["sprint"], s["start_week"], s["end_week"]) for s in sprints_of(PHASES, params(3))] == [(1, 5, 7), (2, 8, 10)]


def test_the_last_sprint_ends_where_build_ends():
    assert [(s["start_week"], s["end_week"]) for s in sprints_of(PHASES, params(4))] == [(5, 8), (9, 10)]


def test_no_build_weeks_or_no_rules_means_no_sprints():
    empty = [{"key": "build", "weeks": 0, "start_week": None, "end_week": None}]
    assert sprints_of(empty, params(2)) == [] and sprints_of(PHASES, None) == []
