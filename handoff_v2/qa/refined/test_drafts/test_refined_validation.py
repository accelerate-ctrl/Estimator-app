"""DRAFT for package P2 (PLAN.md 53.4 P2, 53.5): the rule set and its validation.

Proves, for `app.rule_params.validate`:
  - each validation rule of PLAN 52.10 row 2 refuses its invalid value and lets the nearest valid
    value through (PLAN 52.12 principle 4);
  - the two matching rules of PLAN 52.6 rows 1 and 2 (the MuleSoft label; labels and platforms
    that differ only in case or spacing);
  - `ratioRoles.bands`: ascending and positive (PLAN 53.4 P2, 53.5);
  - "no rule set that passes can raise in the engine on any random scope" (PLAN 52.12), as a
    Hypothesis property and on a list of extreme rule sets.

Expected to FAIL before P2 is built: today's `RuleParams` forbids the key `ratioRoles.bands`, so
every "nearest valid" case is refused, and none of the new rules exists.

ASSUMPTIONS (where the plan does not fix an interface detail; the builder matches these or tells QA)

  V1  `validate(params, *, rates, gsim_platforms, gsim_roles) -> list[dict]` keeps its signature;
      every failure carries "path", the dotted path of the offending value (as today:
      "rounding.step", "builderLadder.1.maxSprints", "platforms.aliases.<alias>"). A test asks only
      that SOME failure's path starts with one of the prefixes it names; the paired "nearest valid"
      test asks for no failure at all.
  V2  `ratioRoles.bands` is REQUIRED (a rule set without it is refused, since the engine cannot run
      without it), holds EXACTLY three numbers (PLAN 53.4 P2: "three ascending positive numbers"),
      strictly ascending, each greater than 0.
  V3  "ladder builders consecutive" means 1, 2, 3, ...: starting at 1 and rising by one (Calc B24
      reads INDEX(Ladder_Min, Lead_Builders), which only works for that shape).
  V4  "phase weeks and thresholds whole numbers" covers the fourteen values under `phases` (eleven
      week counts and the three sprint thresholds P25, P29, P31). A whole number written as a float
      (2.0) is whole. The size thresholds P17 / P18 and P10 are hours and stay as they are.
  V5  "labels distinct and non-empty" covers P36-P39 and `staffing.solutionArchitectScopeLabels`
      taken together, compared on lower(collapse_spaces(trim(text))) (PLAN 52.6 row 2), and P40.
      A label of spaces only is empty.
  V6  The MuleSoft label "resolves to a canonical platform" when its key equals the key of a
      canonical platform. Whether an ALIAS may be used as the label is not decided by the plan
      (REVIEW_NOTES.md, item 9); the only thing tested is that validation and the engine agree.
  V7  Two rule sets are valid by the plan as written (no listed rule refuses them) but the builder
      or the owner may reasonably decide to refuse them: every phase at 0 weeks (a project of 0
      weeks), and bands above the weekly maximum P5. For these two the test is conditional: IF
      validation accepts the rule set, the engine must not raise on any scope. Today a 0-week rule
      set is accepted and the engine raises DivisionByZero on a scoped Architect line
      (REVIEW_NOTES.md, finding F1).
"""
import copy

import pytest
from hypothesis import HealthCheck, assume, given, settings, strategies as st

from app import rule_params
from app.engine import run

from refined_support import DEAL, GSIM_PLATFORMS, GSIM_ROLES, PARAMS, RATES, refined_params, signature


def failures(params, roles=None, platforms=None):
    return rule_params.validate(params, rates=RATES, gsim_platforms=platforms or GSIM_PLATFORMS, gsim_roles=roles or GSIM_ROLES)


def refused(params, prefixes, roles=None):
    got = failures(params, roles)
    paths = [f.get("path", "") for f in got]
    assert any(p.startswith(prefix) for p in paths for prefix in prefixes), \
        f"expected a refusal on one of {prefixes}; validate returned {got}"


def accepted(params, roles=None):
    got = failures(params, roles)
    assert got == [], f"the nearest valid rule set is refused: {got}"


def ladder(*rungs):
    return [{"builders": b, "minSprints": lo, "maxSprints": hi} for b, lo, hi in rungs]


SEED_LADDER = ladder((1, 0, 4), (2, 3, 6), (3, 6, None))


def test_the_seeded_rule_set_with_the_bands_is_valid():
    accepted(PARAMS)
    assert PARAMS["ratioRoles"]["bands"] == [10, 20, 40]


# ---- PLAN 52.10 row 2: one refusing value and the nearest valid value for each rule -------------------
# (rule, the change that must be refused, path prefixes one failure must carry, the nearest valid change)
NUMBER_RULES = [
    ("P1 > 0", {"time__hoursPerFteWeek": 0}, ("time.hoursPerFteWeek",), {"time__hoursPerFteWeek": 40}),
    ("P2 >= 1", {"time__sprintLengthWeeks": 0}, ("time.sprintLengthWeeks",), {"time__sprintLengthWeeks": 1}),
    ("P2 whole (0.5)", {"time__sprintLengthWeeks": 0.5}, ("time.sprintLengthWeeks",), {"time__sprintLengthWeeks": 1}),
    ("P2 whole (1.5)", {"time__sprintLengthWeeks": 1.5}, ("time.sprintLengthWeeks",), {"time__sprintLengthWeeks": 2}),
    ("P2 whole (2.5)", {"time__sprintLengthWeeks": 2.5}, ("time.sprintLengthWeeks",), {"time__sprintLengthWeeks": 3}),
    ("P4 > 0", {"rounding__min": 0}, ("rounding.min",), {"rounding__min": 0.01}),
    ("P5 <= P1 (just above)", {"rounding__max": 40.01}, ("rounding.max", "time.hoursPerFteWeek"), {"rounding__max": 40}),
    ("P5 <= P1 (P1 lowered)", {"time__hoursPerFteWeek": 39.99}, ("rounding.max", "time.hoursPerFteWeek"), {"time__hoursPerFteWeek": 40}),
    ("P16 > 0", {"scopedRoles__dataArchitectAssessmentHrsPerWeek": 0}, ("scopedRoles.dataArchitectAssessmentHrsPerWeek",),
     {"scopedRoles__dataArchitectAssessmentHrsPerWeek": 0.01}),
    ("P29 <= P31", {"phases__trainingSmallMaxSprints": 9}, ("phases.trainingSmallMaxSprints", "phases.trainingLargeMinSprints"),
     {"phases__trainingSmallMaxSprints": 8}),
    ("P29 <= P31 (P31 lowered)", {"phases__trainingLargeMinSprints": 2}, ("phases.trainingSmallMaxSprints", "phases.trainingLargeMinSprints"),
     {"phases__trainingLargeMinSprints": 3}),
]


@pytest.mark.parametrize("rule,bad,prefixes,good", NUMBER_RULES, ids=[r[0] for r in NUMBER_RULES])
def test_number_rule_refuses_its_invalid_value(rule, bad, prefixes, good):
    refused(refined_params(**bad), prefixes)


@pytest.mark.parametrize("rule,bad,prefixes,good", NUMBER_RULES, ids=[r[0] for r in NUMBER_RULES])
def test_number_rule_lets_the_nearest_valid_value_through(rule, bad, prefixes, good):
    accepted(refined_params(**good))


def test_p5_below_p1_and_a_float_written_whole_number_are_valid():
    accepted(refined_params(rounding__max=39.99))                 # P5 below P1
    accepted(refined_params(time__sprintLengthWeeks=2.0))         # V4: 2.0 is whole
    accepted(refined_params(phases__goLiveWeeks=1.0))


PHASE_KEYS = sorted(PARAMS["phases"])


def test_there_are_fourteen_phase_values():
    assert len(PHASE_KEYS) == 14


@pytest.mark.parametrize("name", PHASE_KEYS)
def test_a_fractional_phase_week_or_threshold_is_refused(name):
    """PLAN 52.10 rows 2 and 3: refused at validation, where the timeline used to truncate it."""
    refused(refined_params(**{f"phases__{name}": PARAMS["phases"][name] + 0.5}), (f"phases.{name}",))


@pytest.mark.parametrize("name", PHASE_KEYS)
def test_the_whole_phase_value_is_accepted(name):
    accepted(refined_params(**{f"phases__{name}": PARAMS["phases"][name]}))
    if name not in ("trainingSmallMaxSprints",):                  # +1 keeps P29 <= P31 for every other key
        accepted(refined_params(**{f"phases__{name}": PARAMS["phases"][name] + 1}))


# ---- the builder ladder ---------------------------------------------------------------------------
LADDER_RULES = [
    ("builders consecutive: a gap", ladder((1, 0, 4), (3, 3, 6), (4, 6, None)), SEED_LADDER),
    ("builders consecutive: starts at 2 (V3)", ladder((2, 0, 4), (3, 3, 6), (4, 6, None)), SEED_LADDER),
    ("a rung's maximum >= 1", ladder((1, 0, 0), (2, 3, 6), (3, 6, None)), ladder((1, 0, 1), (2, 3, 6), (3, 6, None))),
    ("the last rung open", ladder((1, 0, 4), (2, 3, 6), (3, 6, 9)), SEED_LADDER),
    ("the last rung open: one rung", ladder((1, 0, 4)), ladder((1, 0, None))),
]


@pytest.mark.parametrize("rule,bad,good", LADDER_RULES, ids=[r[0] for r in LADDER_RULES])
def test_ladder_rule_refuses(rule, bad, good):
    refused(refined_params(builderLadder=bad), ("builderLadder",))


@pytest.mark.parametrize("rule,bad,good", LADDER_RULES, ids=[r[0] for r in LADDER_RULES])
def test_ladder_rule_accepts_the_nearest_valid_ladder(rule, bad, good):
    accepted(refined_params(builderLadder=good))


# ---- labels: distinct and non-empty (52.10 row 2), compared on the key (52.6 row 2) -------------------
def _roles(*extra):
    return GSIM_ROLES | set(extra)          # the library is widened so that only the NEW rule can refuse


LABEL_RULES = [
    ("P36 empty", {"scopeRoleLabels__developer": ""}, ("scopeRoleLabels",), _roles("")),
    ("P37 spaces only (V5)", {"scopeRoleLabels__consultant": "   "}, ("scopeRoleLabels",), _roles("   ")),
    ("P36 = P37 exactly", {"scopeRoleLabels__consultant": "Developer"}, ("scopeRoleLabels",), _roles()),
    ("P36, P37 differ only in case", {"scopeRoleLabels__consultant": "developer"}, ("scopeRoleLabels",), _roles("developer")),
    ("P38, P39 differ only in spacing", {"scopeRoleLabels__dataArchitect": " Change  Management Consultant "}, ("scopeRoleLabels",),
     _roles(" Change  Management Consultant ")),
    ("two Solution Architect labels differ only in case", {"staffing__solutionArchitectScopeLabels": ["Solution Architect", "solution architect"]},
     ("staffing.solutionArchitectScopeLabels",), _roles("solution architect")),
    ("a Solution Architect label equal to P36 (V5)", {"staffing__solutionArchitectScopeLabels": ["Solution Architect", "DEVELOPER"]},
     ("staffing.solutionArchitectScopeLabels", "scopeRoleLabels"), _roles("DEVELOPER")),
    ("an empty Solution Architect label", {"staffing__solutionArchitectScopeLabels": ["Solution Architect", ""]},
     ("staffing.solutionArchitectScopeLabels",), _roles("")),
]


@pytest.mark.parametrize("rule,bad,prefixes,roles", LABEL_RULES, ids=[r[0] for r in LABEL_RULES])
def test_label_rule_refuses(rule, bad, prefixes, roles):
    refused(refined_params(**bad), prefixes, roles)


def test_distinct_labels_are_accepted_whatever_the_library_contains():
    """The nearest valid case of every label rule: the seeded labels, with the widened library."""
    accepted(PARAMS, _roles("", "   ", "developer", " Change  Management Consultant ", "solution architect", "DEVELOPER"))
    accepted(refined_params(staffing__solutionArchitectScopeLabels=["Solution Architect"]))


def test_two_canonical_platforms_that_differ_only_in_case_are_refused():
    canonical = PARAMS["platforms"]["canonical"]
    refused(refined_params(platforms__canonical=canonical + ["data cloud"]), ("platforms.canonical",))
    refused(refined_params(platforms__canonical=canonical + [" Data  Cloud "]), ("platforms.canonical",))
    accepted(refined_params(platforms__canonical=canonical + ["Service Cloud"]))


def test_an_alias_may_not_collide_with_another_platforms_key():
    aliases = dict(PARAMS["platforms"]["aliases"])
    refused(refined_params(platforms__aliases={**aliases, "data cloud": "Marketing Cloud"}), ("platforms.aliases",))
    accepted(refined_params(platforms__aliases={**aliases, "data cloud": "Data Cloud"}))     # its own platform's key: no collision
    assert aliases["mulesoft"] == "MuleSoft"                                                   # the seed already does this


# ---- PLAN 52.6 row 1: the MuleSoft label -------------------------------------------------------------
MULE_SCOPE = [{"id": "L1", "line_no": 1, "platform": "MuleSoft", "role": "Developer", "hours": 200},
              {"id": "L2", "line_no": 2, "platform": "mulesoft", "role": "Consultant", "hours": 90},
              {"id": "L3", "line_no": 3, "platform": "Data Cloud", "role": "Developer", "hours": 120}]


@pytest.mark.parametrize("label", ["", "   ", "Boomi", "MuleSoft Platform X"])
def test_a_mulesoft_label_that_is_no_canonical_platform_is_refused(label):
    refused(refined_params(platformLabels__mulesoft=label), ("platformLabels.mulesoft",))


@pytest.mark.parametrize("label", ["MuleSoft", "Mulesoft", "MULESOFT", "MuleSoft ", "  mulesoft"])
def test_a_case_or_spacing_variant_of_the_mulesoft_label_is_valid_and_changes_nothing(label):
    params = refined_params(platformLabels__mulesoft=label)
    accepted(params)
    base = run(MULE_SCOPE, {**DEAL, "complexity": "Medium"}, PARAMS, RATES)
    other = run(MULE_SCOPE, {**DEAL, "complexity": "Medium"}, params, RATES)
    assert signature(other) == signature(base)
    keys = [r.row_key for r in other.rows]
    assert "damule" in keys and "sa|MuleSoft" not in keys and "MULESOFT_CONSULTANT" in [c.code for c in other.checks]


@pytest.mark.parametrize("label", ["mule soft", "anypoint", "PLT-MS"])
def test_validation_and_the_engine_agree_on_an_alias_used_as_the_mulesoft_label(label):
    """V6. The plan does not say whether an alias is a valid label. Whichever is built, a label the
    validation accepts must be MuleSoft to the engine: no silent Solution Architect, no lost Data Architect."""
    params = refined_params(platformLabels__mulesoft=label)
    if failures(params):
        return
    base = run(MULE_SCOPE, {**DEAL, "complexity": "Medium"}, PARAMS, RATES)
    assert signature(run(MULE_SCOPE, {**DEAL, "complexity": "Medium"}, params, RATES)) == signature(base)


# ---- ratioRoles.bands (PLAN 53.4 P2, 53.5: ascending and positive) -----------------------------------
BAD_BANDS = [("empty", []), ("two values (V2)", [10, 20]), ("four values (V2)", [10, 20, 40, 80]),
             ("descending", [40, 20, 10]), ("out of order", [20, 10, 40]), ("a repeated value", [10, 10, 40]),
             ("a repeated top value", [10, 40, 40]), ("zero", [0, 20, 40]), ("negative", [-10, 20, 40]),
             ("not a number", [10, "twenty", 40]), ("null", [10, None, 40]), ("not a list", 20)]


@pytest.mark.parametrize("name,bands", BAD_BANDS, ids=[b[0] for b in BAD_BANDS])
def test_bands_are_refused(name, bands):
    refused(refined_params(ratioRoles__bands=bands), ("ratioRoles.bands",))


def test_a_rule_set_without_bands_is_refused():
    params = copy.deepcopy(PARAMS)
    del params["ratioRoles"]["bands"]
    refused(params, ("ratioRoles.bands", "ratioRoles"))


@pytest.mark.parametrize("bands", [[10, 20, 40], [0.01, 20, 40], [10, 10.01, 40], [10, 20, 20.01], [5, 15, 25], [8, 20, 50]])
def test_ascending_positive_bands_are_accepted(bands):
    accepted(refined_params(ratioRoles__bands=bands))


# ---- "no rule set that passes can raise in the engine on any random scope" (PLAN 52.12) ----------------
PLATFORMS = ["Agentforce", "Data Cloud", "data cloud", "Marketing Cloud", "MuleSoft", "Mulesoft", "mule soft", "FSC",
             "Experience Cloud", "Change Management", "Data Migration", "Service Cloud", "", "  "]
ROLES = ["Developer", " developer ", "Consultant", "CONSULTANT", "Change Management Consultant", "Data Architect",
         "Solution Architect", "Architect", "Tester", ""]
HOURS = st.one_of(st.just(0), st.integers(0, 400), st.integers(0, 6000), st.decimals(min_value=0, max_value=300, places=2))
LINE = st.fixed_dictionaries({"platform": st.sampled_from(PLATFORMS), "role": st.sampled_from(ROLES), "hours": HOURS})
DEALS = st.fixed_dictionaries({"complexity": st.sampled_from(["Low", "Medium", "High"]), "risk": st.sampled_from(["Low", "Medium", "High"]),
                               "newLogo": st.booleans(), "location": st.sampled_from(["Onshore", "Nearshore", "Offshore"])})
SCOPE = st.lists(LINE, min_size=0, max_size=12)

# every numeric leaf with values on both sides of its rule; a draw changes a few of them at once
LEAF_OPTIONS = {
    "time__hoursPerFteWeek": [0, 0.01, 8, 20, 37.5, 40, 45, 80],
    "time__sprintLengthWeeks": [0, 0.5, 1, 1.5, 2, 3, 4],
    "rounding__step": [0, 0.01, 1, 2.5, 5, 10, 40],
    "rounding__min": [0, 0.01, 1, 5, 10, 40],
    "rounding__max": [0.01, 5, 20, 40, 40.01, 60],
    "buildRoles__postBuildPct": [0, 0.01, 0.5, 1],
    "ratioRoles__businessAnalystPct": [0, 0.01, 0.25, 1],
    "ratioRoles__projectManagerPct": [0, 0.1, 0.25, 1],
    "ratioRoles__solutionArchitectPct": [0, 0.25, 0.5, 1],
    "ratioRoles__solutionArchitectMinPlatformHours": [0, 0.01, 80, 5000],
    "ratioRoles__offshoreQaPct": [0, 0.25, 1],
    "ratioRoles__dataArchitectMulesoftPct": [0, 0.25, 1],
    "ratioRoles__changeManagementPct": [0, 0.5, 1, 2],
    "ratioRoles__bands": [[10, 20, 40], [0.01, 0.02, 0.03], [5, 15, 25], [1, 2, 400], [40, 20, 10], [0, 20, 40], [10, 20], []],
    "fixedRoles__principalLowHrsPerWeek": [0, 5, 40],
    "fixedRoles__technicalDirectorLowHrsPerWeek": [0, 5],
    "fixedRoles__mediumHrsPerWeek": [0, 5, 20],
    "fixedRoles__highHrsPerWeek": [0, 10, 40],
    "scopedRoles__dataArchitectAssessmentHrsPerWeek": [0, 0.01, 5, 20, 40],
    "size__smallBelowHours": [0, 1, 400, 1200],
    "size__mediumUpToHours": [0, 400, 1200, 100000],
    "contingencyPct__Low": [0, 0.5, 1],
    "contingencyPct__Medium": [0, 0.05, 1],
    "contingencyPct__High": [0, 0.1, 1],
    "builderLadder": [SEED_LADDER, ladder((1, 0, None)), ladder((1, 0, 1), (2, 1, None)), ladder((1, 0, 4), (2, 3, 6), (3, 6, 9)),
                      ladder((1, 0, 0), (2, 3, None)), ladder((1, 2, 4), (2, 3, 6), (3, 6, 12), (4, 12, None)), ladder((1, 0, 4), (3, 3, None))],
    "platformLabels__mulesoft": ["MuleSoft", "Mulesoft", " mulesoft ", "Boomi", ""],
    **{f"phases__{k}": [0, 0.5, 1, 2, 3, 9, 30] for k in PARAMS["phases"]},
}
CHANGES = st.dictionaries(st.sampled_from(sorted(LEAF_OPTIONS)), st.integers(0, 7), max_size=6)


def _params_from(changes):
    return refined_params(**{path: LEAF_OPTIONS[path][i % len(LEAF_OPTIONS[path])] for path, i in changes.items()})


def _run_and_check(lines, deal, params):
    numbered = [{"id": f"L{i + 1}", "line_no": i + 1, **ln} for i, ln in enumerate(lines)]
    result = run(numbered, deal, params, RATES)                   # must not raise
    assert result.derived["total_weeks"] >= 0
    for r in result.rows:
        assert len(r.weekly) == result.derived["total_weeks"] and all(w >= 0 for w in r.weekly) and r.hours > 0
    return result


@settings(max_examples=1500, deadline=None, database=None,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much, HealthCheck.data_too_large])
@given(CHANGES, SCOPE, DEALS)
def test_no_accepted_rule_set_can_raise_in_the_engine(changes, lines, deal):
    params = _params_from(changes)
    assume(not failures(params))
    _run_and_check(lines, deal, params)


def test_the_property_above_is_not_vacuous():
    """Of the single-leaf changes, a good share is valid and a good share is refused: the strategy
    reaches both sides of the validation."""
    valid = invalid = 0
    for path, options in LEAF_OPTIONS.items():
        for value in options:
            if failures(refined_params(**{path: value})):
                invalid += 1
            else:
                valid += 1
    assert valid >= 100 and invalid >= 30, (valid, invalid)


EXTREME_BUT_VALID = {
    "every phase 0 weeks": {f"phases__{k}": 0 for k in PARAMS["phases"]},
    "every phase 0 weeks but the thresholds": {f"phases__{k}": 0 for k in PARAMS["phases"] if k.endswith("Weeks") or k.endswith("WeeksLarge") or k.endswith("High")},
    "every share 0": {f"ratioRoles__{k}": 0 for k in PARAMS["ratioRoles"] if k.endswith("Pct")},
    "every share at its maximum": {**{f"ratioRoles__{k}": 1 for k in PARAMS["ratioRoles"] if k.endswith("Pct")}, "ratioRoles__changeManagementPct": 2},
    "no post-build": {"buildRoles__postBuildPct": 0},
    "fixed roles 0": {f"fixedRoles__{k}": 0 for k in PARAMS["fixedRoles"]},
    "smallest bands": {"ratioRoles__bands": [0.01, 0.02, 0.03]},
    # "bands above the weekly maximum (V7)" ([50, 100, 400]) left this table on the ruling that the top band is not above P5:
    # it is a refusal, asserted in backend/tests/test_qa_v7_rulings.py (QA review of P12)
    "one open rung": {"builderLadder": ladder((1, 0, None))},
    "one-week sprints": {"time__sprintLengthWeeks": 1},
    "smallest assessment rate": {"scopedRoles__dataArchitectAssessmentHrsPerWeek": 0.01},
    "smallest weekly minimum": {"rounding__min": 0.01},
    "step = min = max = P1": {"rounding__step": 40, "rounding__min": 40, "rounding__max": 40},
    "no size bands": {"size__smallBelowHours": 0, "size__mediumUpToHours": 0},
    "no Solution Architect minimum": {"ratioRoles__solutionArchitectMinPlatformHours": 0},
}
CONTESTED = set()   # decided (coordinator's ruling, PLAN 53.5): the phase-0 sets are valid; see backend/tests/test_qa_v7_rulings.py
SCOPES = {
    "empty": [],
    "a scoped Architect and nothing else (D12, no lane)": [{"platform": "Data Cloud", "role": "Architect", "hours": 10}],
    "Change Management and Data Architect only": [{"platform": "Change Management", "role": "Change Management Consultant", "hours": 28},
                                                 {"platform": "Data Migration", "role": "Data Architect", "hours": 80}],
    "one hour": [{"platform": "Agentforce", "role": "Developer", "hours": 1}],
    "a cent of an hour": [{"platform": "Agentforce", "role": "Consultant", "hours": "0.01"}],
    "everything": [{"platform": "MuleSoft", "role": "Developer", "hours": 2500}, {"platform": "mulesoft", "role": "Consultant", "hours": 61},
                   {"platform": "Marketing Cloud", "role": "Developer", "hours": 79.99}, {"platform": "Marketing Cloud", "role": "Solution Architect", "hours": 5000},
                   {"platform": "Change Management", "role": "Change Management Consultant", "hours": 4000},
                   {"platform": "Data Migration", "role": "Data Architect", "hours": 3000}, {"platform": "nCino", "role": "Tester", "hours": 12},
                   {"platform": "", "role": "Developer", "hours": 5}, {"platform": "Data Cloud", "role": "Developer", "hours": 0}],
}


@pytest.mark.parametrize("name", sorted(EXTREME_BUT_VALID))
def test_an_extreme_rule_set_that_validation_accepts_runs_on_every_scope(name):
    params = refined_params(**EXTREME_BUT_VALID[name])
    if name in CONTESTED:
        if failures(params):
            pytest.skip("validation refuses this rule set, so the engine never runs on it (assumption V7)")
    else:
        accepted(params)
    for scope_name, lines in SCOPES.items():
        for deal in ({**DEAL}, {"complexity": "High", "risk": "High", "newLogo": True, "location": "Offshore"}):
            try:
                _run_and_check(lines, deal, params)
            except Exception as exc:                              # noqa: BLE001
                pytest.fail(f"rule set '{name}', scope '{scope_name}', {deal['complexity']}: the engine raised {type(exc).__name__}: {exc}")


@pytest.mark.parametrize("path,value", [("time__hoursPerFteWeek", 0), ("time__sprintLengthWeeks", 0),
                                        ("scopedRoles__dataArchitectAssessmentHrsPerWeek", 0), ("rounding__step", 0)])
def test_the_values_that_divide_by_zero_in_the_engine_are_refused(path, value):
    """PLAN 52.10 row 2: 'Zero for P1, P2 or P16 raises a division error in the engine'. (P3 = 0 is already refused today.)"""
    assert failures(refined_params(**{path: value}))
