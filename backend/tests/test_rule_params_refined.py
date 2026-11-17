"""The publish validation added with the refined estimating model (PLAN.md §52.10 row 2, §52.6
rows 1–2, §53.4 P2; handoff_v2/docs/10 §4.1; document 13 REF-006, REF-007).

Each rule is tested twice: it refuses its invalid value, and it lets the nearest valid value
through with the whole rule set still valid. The inputs are the seeded rule set with one value
changed; nothing here comes from an estimate.
"""
import copy
import json
import random
from pathlib import Path

import pytest

from app import rule_params
from app.engine import run

REPO = Path(__file__).resolve().parents[2]
SEED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
PARAMS, RATES = SEED["params"], SEED["rates"]
GSIM_PLATFORMS = set(PARAMS["platforms"]["canonical"])
GSIM_ROLES = set(PARAMS["scopeRoleLabels"].values()) | set(PARAMS["staffing"]["solutionArchitectScopeLabels"])
PHASE_KEYS = sorted(PARAMS["phases"])


def validate(params):
    return rule_params.validate(params, rates=RATES, gsim_platforms=GSIM_PLATFORMS, gsim_roles=GSIM_ROLES)


def changed(**changes):
    """The seeded rule set with the dotted paths set (a list index is a number in the path)."""
    p = copy.deepcopy(PARAMS)
    for path, value in changes.items():
        node = p
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[int(k)] if isinstance(node, list) else node[k]
        last = keys[-1]
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value
    return p


def refused(params, path, fragment=""):
    return [f for f in validate(params) if f["path"] == path and fragment in f["text"]]


def test_the_seeded_rule_set_is_valid_and_carries_the_bands():
    assert validate(PARAMS) == []
    assert PARAMS["ratioRoles"]["bands"] == [10, 20, 40]


# ---- ratioRoles.bands (PLAN §52.3, §53.4 P2) --------------------------------------------------
@pytest.mark.parametrize("bands,fragment", [
    ([], "at least one"),                                               # none
    ([10, 20, 40.01], "above P5"), ([50], "above P5"),                   # the top band may not exceed the weekly maximum
    ([10, 10, 40], "ascending"), ([20, 10, 40], "ascending"),            # not strictly ascending
    ([0, 20, 40], "greater than 0"), ([-10, 20, 40], "greater than 0"),  # not positive
    ([10.005, 20, 40], "2 decimal places"),                              # hours precision
])
def test_bands_are_refused(bands, fragment):
    assert refused(changed(ratioRoles__bands=bands), "ratioRoles.bands", fragment), validate(changed(ratioRoles__bands=bands))


@pytest.mark.parametrize("bands", [[10, 20, 40], [0.01, 20, 40], [10], [10, 20], [5, 10, 20, 40], [7.5, 15, 30], [10, 20, 39.99]])
def test_bands_are_accepted(bands):
    assert validate(changed(ratioRoles__bands=bands)) == []


def test_bands_must_be_a_list_of_numbers():
    for bad in (None, 10, "10,20,40", [10, "20", 40], [10, None, 40]):
        failures = validate(changed(ratioRoles__bands=bad))
        assert any(f["path"].startswith("ratioRoles.bands") for f in failures), (bad, failures)
    missing = copy.deepcopy(PARAMS)
    del missing["ratioRoles"]["bands"]
    assert any(f["path"] == "ratioRoles.bands" for f in validate(missing))


# ---- §52.10 row 2: the numbers the engine divides by, and the whole numbers --------------------
def test_p1_must_be_greater_than_zero():
    assert refused(changed(time__hoursPerFteWeek=0), "time.hoursPerFteWeek", "greater than 0")
    # the nearest valid value: the smallest positive hours figure, with the band it bounds (P5 ≤ P1)
    smallest = changed(time__hoursPerFteWeek=0.01, rounding__step=0.01, rounding__min=0.01, rounding__max=0.01, ratioRoles__bands=[0.01])
    assert validate(smallest) == []


@pytest.mark.parametrize("value", [0, 1.5, 0.5, 2.25])
def test_p2_must_be_a_whole_number_of_at_least_one(value):
    assert refused(changed(time__sprintLengthWeeks=value), "time.sprintLengthWeeks", "whole number of 1 or more")


@pytest.mark.parametrize("value", [1, 2, 3, 2.0])
def test_p2_whole_numbers_are_accepted(value):
    assert validate(changed(time__sprintLengthWeeks=value)) == []


def test_p4_must_be_greater_than_zero():
    assert refused(changed(rounding__min=0), "rounding.min", "greater than 0")
    assert validate(changed(rounding__min=0.01)) == []


def test_p5_is_at_most_p1():
    assert refused(changed(time__hoursPerFteWeek=39.99), "rounding.max", "above P1")     # just below
    assert validate(changed(time__hoursPerFteWeek=40)) == []                                # at
    assert validate(changed(time__hoursPerFteWeek=40.01)) == []                             # just above
    assert refused(changed(rounding__max=40.01), "rounding.max", "above P1")
    assert validate(changed(rounding__max=39.99, ratioRoles__bands=[10, 20, 39.99])) == []    # the top band follows P5 down


def test_p16_must_be_greater_than_zero():
    assert refused(changed(scopedRoles__dataArchitectAssessmentHrsPerWeek=0), "scopedRoles.dataArchitectAssessmentHrsPerWeek", "greater than 0")
    assert validate(changed(scopedRoles__dataArchitectAssessmentHrsPerWeek=0.01)) == []


@pytest.mark.parametrize("key", PHASE_KEYS)
def test_a_fractional_phase_week_or_threshold_is_refused(key):
    value = PARAMS["phases"][key]
    assert refused(changed(**{f"phases__{key}": value + 0.5}), f"phases.{key}", "whole number")
    assert validate(changed(**{f"phases__{key}": float(value)})) == []                      # 2.0 is the whole number 2


def test_a_phase_week_of_zero_is_a_whole_number():
    assert validate(changed(phases__uatExtraWeeksHigh=0)) == []


def test_p29_is_at_most_p31():
    assert refused(changed(phases__trainingSmallMaxSprints=9), "phases.trainingSmallMaxSprints", "above P31")   # P31 is 8
    assert validate(changed(phases__trainingSmallMaxSprints=8)) == []
    assert validate(changed(phases__trainingSmallMaxSprints=7)) == []


# ---- the builder ladder ------------------------------------------------------------------------
def test_ladder_builders_are_consecutive_from_one():
    assert refused(changed(builderLadder__0__builders=2, builderLadder__1__builders=3, builderLadder__2__builders=4),
                   "builderLadder.0.builders", "starts at 1 builder")
    assert refused(changed(builderLadder__2__builders=4), "builderLadder.2.builders", "consecutive")
    assert validate(changed(builderLadder__2__builders=3)) == []


def test_a_rungs_maximum_is_at_least_one_and_at_least_its_minimum():
    assert refused(changed(builderLadder__0__maxSprints=0), "builderLadder.0.maxSprints", "at least 1")
    assert validate(changed(builderLadder__0__maxSprints=1)) == []
    assert refused(changed(builderLadder__1__maxSprints=2), "builderLadder.1.maxSprints", "before it starts")   # its minimum is 3
    assert validate(changed(builderLadder__1__maxSprints=3)) == []


def test_the_last_rung_is_open_and_only_the_last():
    assert refused(changed(builderLadder__2__maxSprints=12), "builderLadder.2.maxSprints", "last rung is open-ended")
    assert refused(changed(builderLadder__1__maxSprints=None), "builderLadder.1.maxSprints", "only the last rung")
    assert validate(changed(builderLadder__2__maxSprints=None)) == []


# ---- §52.6 rows 1–2: labels and platforms compared on the key -----------------------------------
def test_scope_role_labels_are_non_empty():
    for key in PARAMS["scopeRoleLabels"]:
        assert refused(changed(**{f"scopeRoleLabels__{key}": "  "}), f"scopeRoleLabels.{key}", "empty")


def test_scope_role_labels_are_distinct_on_the_key():
    # "Developer" twice, and a spelling that differs only in case and spacing
    assert refused(changed(scopeRoleLabels__consultant="Developer"), "scopeRoleLabels.consultant", "same role")
    assert refused(changed(scopeRoleLabels__consultant=" DEVELOPER "), "scopeRoleLabels.consultant", "same role")
    # a Solution Architect scope label that is also a build label
    assert refused(changed(staffing__solutionArchitectScopeLabels=["Solution Architect", "developer"]),
                   "staffing.solutionArchitectScopeLabels.1", "same role")
    assert refused(changed(staffing__solutionArchitectScopeLabels=["Architect", "ARCHITECT"]),
                   "staffing.solutionArchitectScopeLabels.1", "same role")
    assert validate(changed(staffing__solutionArchitectScopeLabels=["Solution Architect", "Architect"])) == []


def test_canonical_platforms_are_distinct_on_the_key():
    canonical = PARAMS["platforms"]["canonical"]
    assert refused(changed(platforms__canonical=canonical + ["data  cloud"]), "platforms.canonical", "same platform")
    assert validate(changed(platforms__canonical=canonical + ["Service Cloud"])) == []


def test_an_alias_may_not_collide_with_another_platforms_key():
    aliases = PARAMS["platforms"]["aliases"]
    assert refused(changed(platforms__aliases={**aliases, "data cloud": "MuleSoft"}), "platforms.aliases.data cloud", "Data Cloud")
    assert validate(changed(platforms__aliases={**aliases, "data cloud": "Data Cloud"})) == []     # its own platform


def test_the_mulesoft_label_is_non_empty_and_resolves_to_a_canonical_platform():
    assert refused(changed(platformLabels__mulesoft=""), "platformLabels.mulesoft", "empty")
    assert refused(changed(platformLabels__mulesoft="Mule X"), "platformLabels.mulesoft", "canonical platform")
    for spelling in ("MuleSoft", "Mulesoft", "MuleSoft ", " MULESOFT"):                          # a canonical platform on the key
        assert validate(changed(platformLabels__mulesoft=spelling)) == [], spelling
    for alias in ("mule", "anypoint", "PLT-MS"):                                                  # an alias is not the platform's name
        assert refused(changed(platformLabels__mulesoft=alias), "platformLabels.mulesoft", "alias"), alias


# ---- every numeric value is a strict, finite number (QA review R2, R3) -------------------------------
# A JSON true, a numeric string, NaN and Infinity are not numbers of a rule set. Each is refused as a
# failure on its own path, and `validate` never raises (the API answers 422 RULES_INVALID, never 500).
NUMERIC_PATHS = ["time__hoursPerFteWeek", "time__sprintLengthWeeks", "rounding__step", "rounding__min", "rounding__max",
                 "buildRoles__postBuildPct", "ratioRoles__projectManagerPct", "ratioRoles__solutionArchitectMinPlatformHours",
                 "ratioRoles__changeManagementPct", "fixedRoles__mediumHrsPerWeek", "scopedRoles__dataArchitectAssessmentHrsPerWeek",
                 "size__smallBelowHours", "contingencyPct__Medium", "phases__goLiveWeeks", "phases__sprint0Threshold",
                 "builderLadder__0__builders", "builderLadder__0__minSprints", "builderLadder__0__maxSprints", "ratioRoles__bands__1",
                 "schema"]
BAD_NUMBERS = {"a JSON true": True, "a JSON false": False, "a numeric string": "40", "an empty string": "",
               "NaN": float("nan"), "Infinity": float("inf"), "minus Infinity": float("-inf"), "a list": [1], "an object": {"value": 1}}


@pytest.mark.parametrize("path", NUMERIC_PATHS)
@pytest.mark.parametrize("kind", sorted(BAD_NUMBERS))
def test_a_value_that_is_not_a_finite_number_is_refused_on_its_path_and_validate_does_not_raise(path, kind):
    failures = validate(changed(**{path: BAD_NUMBERS[kind]}))            # must not raise
    dotted = path.replace("__", ".")
    assert any(f["path"] == dotted for f in failures), (dotted, kind, failures)


def test_null_is_a_number_only_for_the_last_rungs_maximum():
    for path in NUMERIC_PATHS:
        failures = validate(changed(**{path: None}))                     # must not raise
        if path == "builderLadder__0__maxSprints":
            assert any("only the last rung" in f["text"] for f in failures)
        else:
            assert any(f["path"] == path.replace("__", ".") for f in failures), path


def test_every_numeric_leaf_of_the_rule_set_refuses_every_kind_of_non_number():
    """The property of PLAN §52.12 extended to these values: a rule set carrying one of them is never
    accepted, so the engine never runs on it. Every numeric leaf of the seeded rule set, every kind."""
    leaves = [path for path, value in rule_params.flatten(PARAMS).items() if isinstance(value, (int, float)) and not isinstance(value, bool)]
    assert len(leaves) >= 45 and "ratioRoles.bands.0" in leaves and "builderLadder.0.maxSprints" in leaves
    for leaf in leaves:
        for kind, bad in BAD_NUMBERS.items():
            assert validate(changed(**{leaf.replace(".", "__"): bad})), (leaf, kind)


def test_whole_numbers_written_as_floats_and_ints_written_for_hours_are_still_numbers():
    assert validate(changed(time__hoursPerFteWeek=40.0, time__sprintLengthWeeks=2.0, phases__goLiveWeeks=1.0, ratioRoles__bands=[10.0, 20, 40])) == []
    assert validate(changed(buildRoles__postBuildPct=1, contingencyPct__Low=0)) == []      # an int where a share is expected


def test_a_text_value_must_be_text():
    for path in ("scopeRoleLabels__developer", "platformLabels__mulesoft", "locationMap__Onshore__developerLane", "staffing__roleNames__principal"):
        for bad in (1, True, None, ["Developer"]):
            failures = validate(changed(**{path: bad}))                  # must not raise
            assert any(f["path"] == path.replace("__", ".") for f in failures), (path, bad)


# ---- the console's index -----------------------------------------------------------------------
def test_the_console_can_show_and_edit_the_bands():
    blocks = {path: (label, source) for path, label, source in rule_params.BLOCKS}
    assert "ratioRoles.bands" in blocks and "§52.3" in blocks["ratioRoles.bands"][1]
    assert rule_params.RuleParams.model_validate(PARAMS).ratioRoles.bands == [10, 20, 40]
    assert rule_params.diff(PARAMS, changed(ratioRoles__bands=[10, 20, 30])) == [
        {"path": "ratioRoles.bands.2", "id": None, "before": 40, "after": 30}]


# ---- no rule set that passes can raise in the engine (PLAN §52.12, Validation) -------------------
def _random_params(rng):
    p = copy.deepcopy(PARAMS)
    p1 = rng.choice([8, 20, 37.5, 40, 45])              # a tiny P1 is valid but makes a project of a million weeks
    p["time"]["hoursPerFteWeek"] = p1
    p["time"]["sprintLengthWeeks"] = rng.choice([1, 2, 3, 4])
    hi = rng.choice([x for x in (0.01, 1, 5, 8, 20, 37.5, 40) if x <= p1])
    lo = rng.choice([x for x in (0.01, 1, 5, 8, 20, 37.5, 40) if x <= hi])
    p["rounding"] = {"step": rng.choice([0.01, 0.5, 1, 5, 10]), "min": lo, "max": hi}
    p["buildRoles"]["postBuildPct"] = rng.choice([0, 0.25, 0.5, 1])
    for k in ("businessAnalystPct", "projectManagerPct", "solutionArchitectPct", "offshoreQaPct", "dataArchitectMulesoftPct"):
        p["ratioRoles"][k] = rng.choice([0, 0.01, 0.25, 0.5, 1])
    p["ratioRoles"]["solutionArchitectMinPlatformHours"] = rng.choice([0, 1, 80, 500])
    p["ratioRoles"]["changeManagementPct"] = rng.choice([0, 0.5, 1, 2])
    allowed = [b for b in (0.01, 1, 5, 10, 15, 20, 30, 40) if b <= hi]              # the top band may not exceed P5
    p["ratioRoles"]["bands"] = sorted(rng.sample(allowed, rng.randint(1, min(4, len(allowed)))))
    for k in p["fixedRoles"]:
        p["fixedRoles"][k] = rng.choice([0, 5, 10, 40])
    p["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"] = rng.choice([0.01, 1, 20, 40])
    small = rng.choice([0, 1, 400, 1000])
    p["size"] = {"smallBelowHours": small, "mediumUpToHours": small + rng.choice([0, 1, 800])}
    for k in p["contingencyPct"]:
        p["contingencyPct"][k] = rng.choice([0, 0.05, 0.1, 1])
    for k in p["phases"]:
        p["phases"][k] = rng.choice([0, 1, 2, 3, 6])
    p["phases"]["trainingLargeMinSprints"] = p["phases"]["trainingSmallMaxSprints"] + rng.choice([0, 1, 5])
    rungs = rng.choice([1, 2, 3, 4])
    ladder, lo_s = [], 0
    for i in range(rungs):
        hi_s = None if i == rungs - 1 else max(1, lo_s) + rng.choice([0, 1, 3])
        ladder.append({"builders": i + 1, "minSprints": lo_s, "maxSprints": hi_s})
        lo_s = (hi_s or 0) + rng.choice([0, 1])
    p["builderLadder"] = ladder
    return p


def _random_scope(rng):
    platforms = PARAMS["platforms"]["canonical"] + ["mulesoft", "Mule Soft", "", "Unknown Cloud", " data cloud "]
    roles = list(PARAMS["scopeRoleLabels"].values()) + PARAMS["staffing"]["solutionArchitectScopeLabels"] + ["Tester", "", " developer "]
    hours = [0, 0.01, 0.5, 1, 7.25, 40, 80, 319.99, 320, 320.01, 960, 961, 2500]
    lines = [{"id": f"L{i + 1}", "line_no": i + 1, "platform": rng.choice(platforms), "role": rng.choice(roles), "hours": rng.choice(hours)}
             for i in range(rng.choice([0, 1, 2, 5, 12]))]
    deal = {"complexity": rng.choice(["Low", "Medium", "High"]), "risk": rng.choice(["Low", "Medium", "High"]),
            "newLogo": rng.choice([True, False]), "location": rng.choice(["Onshore", "Nearshore", "Offshore"])}
    return lines, deal


def test_no_rule_set_that_passes_validation_can_raise_in_the_engine():
    rng = random.Random(5212)
    accepted = 0
    for _ in range(300):
        params = _random_params(rng)
        if validate(params):
            continue
        accepted += 1
        for _ in range(4):
            lines, deal = _random_scope(rng)
            result = run(lines, deal, params, RATES)        # must not raise
            assert result.derived["total_weeks"] >= 0
    assert accepted >= 150, accepted
