"""The rule set as a validated document (handoff_v2/docs/10 §4.1).

`RuleParams` is the shape every draft must have before it is saved (TRD-V2-ADM-002); `validate`
adds the rules a shape cannot express — ranges, the ladder's order, the rate card and the
library — and returns the failures the API reports as `RULES_INVALID`. `PARAMETER_INDEX` names
each value's workbook cell (P1–P40, Calc E87 and I90) for the console, and marks the seven
placeholders the rule owner has still to confirm (document 08 OI-1).

This module lives outside `app.engine` on purpose: the engine holds no numeric literal but 0
and 1, and a validator has bounds to state.

Refined estimating model (PLAN.md §52.3, §52.6 rows 1–2, §52.10 row 2; document 10 §4.1):
`ratioRoles.bands` is the one parameter that is not in the workbook, and `validate` refuses every
value the engine could not run on (a zero it divides by, a fractional week it would have to
truncate) and every pair of labels or platforms that the engine's key would read as one.
"""
import copy
import re
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .engine.normalise import key as match_key      # lower(collapse_spaces(trim(text))), document 11 §3

LOCATIONS = ("Onshore", "Nearshore", "Offshore")
RISKS = ("Low", "Medium", "High")
PLACEHOLDERS = ("P6", "P10", "P17", "P18", "P19", "P20", "P21")

# workbook id → (path, label, group); the same map the seed reads the workbook by
# (seed/load_estimating_rules.py PARAMETER_PATHS), pinned by test_v2_publish.py
PARAMETER_INDEX = [
    ("P1", "time.hoursPerFteWeek", "Hours per FTE week", "Timeline"),
    ("P2", "time.sprintLengthWeeks", "Sprint length (weeks)", "Timeline"),
    ("P3", "rounding.step", "Weekly hours step", "Rounding"),
    ("P4", "rounding.min", "Weekly hours minimum", "Rounding"),
    ("P5", "rounding.max", "Weekly hours maximum", "Rounding"),
    ("P6", "buildRoles.postBuildPct", "Post-build share of the build lanes", "Build roles"),
    ("P7", "ratioRoles.businessAnalystPct", "Business Analyst share", "Ratio roles"),
    ("P8", "ratioRoles.projectManagerPct", "Project Manager share", "Ratio roles"),
    ("P9", "ratioRoles.solutionArchitectPct", "Solution Architect share", "Ratio roles"),
    ("P10", "ratioRoles.solutionArchitectMinPlatformHours", "Solution Architect minimum platform hours", "Ratio roles"),
    ("P11", "ratioRoles.offshoreQaPct", "Offshore QA share", "Ratio roles"),
    ("P12", "ratioRoles.dataArchitectMulesoftPct", "Data Architect share on MuleSoft", "Ratio roles"),
    ("Calc E87", "ratioRoles.changeManagementPct", "Change Management share", "Ratio roles"),
    ("P13", "fixedRoles.principalLowHrsPerWeek", "Principal hours per week, Low tier", "Fixed roles"),
    ("Calc I90", "fixedRoles.technicalDirectorLowHrsPerWeek", "Technical Director hours per week, Low tier", "Fixed roles"),
    ("P14", "fixedRoles.mediumHrsPerWeek", "Fixed-role hours per week, Medium tier", "Fixed roles"),
    ("P15", "fixedRoles.highHrsPerWeek", "Fixed-role hours per week, High tier", "Fixed roles"),
    ("P16", "scopedRoles.dataArchitectAssessmentHrsPerWeek", "Data Architect assessment hours per week", "Scope roles"),
    ("P17", "size.smallBelowHours", "Small: build hours below", "Size"),
    ("P18", "size.mediumUpToHours", "Medium: build hours up to", "Size"),
    ("P19", "contingencyPct.Low", "Contingency, Low risk", "Contingency"),
    ("P20", "contingencyPct.Medium", "Contingency, Medium risk", "Contingency"),
    ("P21", "contingencyPct.High", "Contingency, High risk", "Contingency"),
    ("P22", "phases.preKickoffWeeks", "Pre-kickoff weeks", "Phases"),
    ("P23", "phases.preKickoffWeeksNewLogoHigh", "Pre-kickoff weeks, new logo and High", "Phases"),
    ("P24", "phases.discoveryMinWeeks", "Discovery minimum weeks", "Phases"),
    ("P25", "phases.sprint0Threshold", "Sprint 0 threshold (sprints)", "Phases"),
    ("P26", "phases.sprint0Weeks", "Sprint 0 weeks", "Phases"),
    ("P27", "phases.sprint0WeeksLarge", "Sprint 0 weeks, Large", "Phases"),
    ("P28", "phases.uatExtraWeeksHigh", "UAT extra weeks, High", "Phases"),
    ("P29", "phases.trainingSmallMaxSprints", "Training: small up to (sprints)", "Phases"),
    ("P30", "phases.trainingSmallWeeks", "Training weeks, small", "Phases"),
    ("P31", "phases.trainingLargeMinSprints", "Training: large from (sprints)", "Phases"),
    ("P32", "phases.trainingLargeWeeks", "Training weeks, large", "Phases"),
    ("P33", "phases.trainingMidWeeks", "Training weeks, mid", "Phases"),
    ("P34", "phases.goLiveWeeks", "Go-live weeks", "Phases"),
    ("P35", "phases.postGoLiveWeeks", "Post go-live weeks", "Phases"),
    ("P36", "scopeRoleLabels.developer", "Developer role label", "Labels"),
    ("P37", "scopeRoleLabels.consultant", "Consultant role label", "Labels"),
    ("P38", "scopeRoleLabels.changeManagement", "Change Management role label", "Labels"),
    ("P39", "scopeRoleLabels.dataArchitect", "Data Architect role label", "Labels"),
    ("P40", "platformLabels.mulesoft", "MuleSoft platform label", "Labels"),
]
# the blocks the console edits as structures rather than cells
BLOCKS = [
    ("ratioRoles.bands", "Shared-role weekly hours (the nearest of these, a tie going up)", "PLAN.md §52.3; not in the workbook"),
    ("builderLadder", "Builder ladder", "Parameters A48:C50"),
    ("locationMap", "Location staffing", "Parameters A55:C57"),
    ("staffing", "Staffed role names and priced-as", "decisions RC, MS"),
    ("platforms", "Platforms and aliases", "document 11 §3"),
]
INDEX_BY_PATH = {path: (pid, label, group) for pid, path, label, group in PARAMETER_INDEX}
HOUR_PATHS = ("time.hoursPerFteWeek", "rounding.step", "rounding.min", "rounding.max", "ratioRoles.solutionArchitectMinPlatformHours",
              "fixedRoles.principalLowHrsPerWeek", "fixedRoles.technicalDirectorLowHrsPerWeek", "fixedRoles.mediumHrsPerWeek",
              "fixedRoles.highHrsPerWeek", "scopedRoles.dataArchitectAssessmentHrsPerWeek", "size.smallBelowHours", "size.mediumUpToHours")


# Every numeric value of a rule set is a strict, finite number: a JSON true, the text "40", NaN and
# Infinity are refused by the shape itself, on their own path, before any rule is evaluated — so
# `validate` never raises on them and the engine never sees them (QA review R2, R3; PLAN.md §52.12).
# An int is a number wherever a number is expected; the ladder's values are whole numbers.
Num = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Whole = Annotated[int, Field(strict=True)]
Text = Annotated[str, Field(strict=True)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Time(_Strict):
    hoursPerFteWeek: Num
    sprintLengthWeeks: Num


class Rounding(_Strict):
    step: Num
    min: Num
    max: Num


class BuildRoles(_Strict):
    postBuildPct: Num


class RatioRoles(_Strict):
    businessAnalystPct: Num
    projectManagerPct: Num
    solutionArchitectPct: Num
    solutionArchitectMinPlatformHours: Num
    offshoreQaPct: Num
    dataArchitectMulesoftPct: Num
    changeManagementPct: Num
    # the weekly hours the shared roles are rounded to (PLAN.md §52.3); numbers only, never text
    bands: list[Num]


class FixedRoles(_Strict):
    principalLowHrsPerWeek: Num
    technicalDirectorLowHrsPerWeek: Num
    mediumHrsPerWeek: Num
    highHrsPerWeek: Num


class ScopedRoles(_Strict):
    dataArchitectAssessmentHrsPerWeek: Num


class Size(_Strict):
    smallBelowHours: Num
    mediumUpToHours: Num


class ContingencyPct(_Strict):
    Low: Num
    Medium: Num
    High: Num


class Phases(_Strict):
    preKickoffWeeks: Num
    preKickoffWeeksNewLogoHigh: Num
    discoveryMinWeeks: Num
    sprint0Threshold: Num
    sprint0Weeks: Num
    sprint0WeeksLarge: Num
    uatExtraWeeksHigh: Num
    trainingSmallMaxSprints: Num
    trainingSmallWeeks: Num
    trainingLargeMinSprints: Num
    trainingLargeWeeks: Num
    trainingMidWeeks: Num
    goLiveWeeks: Num
    postGoLiveWeeks: Num


class ScopeRoleLabels(_Strict):
    developer: Text
    consultant: Text
    changeManagement: Text
    dataArchitect: Text


class PlatformLabels(_Strict):
    mulesoft: Text


class Rung(_Strict):
    builders: Whole
    minSprints: Whole
    maxSprints: Whole | None


class Lanes(_Strict):
    developerLane: Text
    consultantLane: Text


class RoleNames(_Strict):
    principal: Text
    technicalDirector: Text
    projectManager: Text
    businessAnalyst: Text
    solutionArchitect: Text
    offshoreQa: Text
    dataArchitect: Text
    changeManagement: Text


# Settings a rule set published by an earlier release may still carry and the rules no longer have. A published version is
# never edited, so it keeps them; no calculation runs on such a set (`publishing_problem`), and a draft made from it does
# not carry them on.
RETIRED_PATHS = ("staffing.solutionArchitectScopeLabels",)       # decision D12, removed in release 2.1.0 (PLAN.md §53.9 answer 9)


def has_path(params: dict, path: str) -> bool:
    node = params
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def without_retired(params: dict) -> dict:
    """A copy of the parameters without the retired settings."""
    out = copy.deepcopy(params)
    for path in RETIRED_PATHS:
        if has_path(out, path):
            *parents, leaf = path.split(".")
            node = out
            for part in parents:
                node = node[part]
            del node[leaf]
    return out


class Staffing(_Strict):
    roleNames: RoleNames
    pricedAs: dict[str, Text]


class Platforms(_Strict):
    canonical: list[Text]
    aliases: dict[str, Text]


class RuleParams(_Strict):
    # "schema" shadows a BaseModel attribute, so the document key is carried by an alias
    schema_: Whole = Field(alias="schema")
    time: Time
    rounding: Rounding
    buildRoles: BuildRoles
    ratioRoles: RatioRoles
    fixedRoles: FixedRoles
    scopedRoles: ScopedRoles
    size: Size
    contingencyPct: ContingencyPct
    phases: Phases
    scopeRoleLabels: ScopeRoleLabels
    platformLabels: PlatformLabels
    builderLadder: list[Rung]
    locationMap: dict[str, Lanes]
    staffing: Staffing
    platforms: Platforms

    model_config = ConfigDict(extra="forbid", populate_by_name=True)



def shape_failures(params) -> list[dict]:
    """The Pydantic failures of a document that is not a rule set, as the API reports them."""
    if not isinstance(params, dict):
        return [{"path": "", "text": "The rule set must be a JSON object."}]
    try:
        RuleParams.model_validate(params)
    except ValidationError as e:
        return [{"path": ".".join(str(p) for p in err["loc"]).replace("schema_", "schema"), "text": err["msg"]} for err in e.errors()]
    if params.get("schema") != 1:
        return [{"path": "schema", "text": "schema must be 1."}]
    return []


def publishing_problem(params) -> str | None:
    """Why a PUBLISHED rule set is not one the rules of this release can run on, or None when it is: it lacks a setting the
    rules need (a rule added since it was published), or carries one the rules no longer have (a rule removed since). A
    published version is never edited, so such a set stays as it is until an Administrator publishes a new one; no estimate
    is calculated on it, and a full estimate produced under it is not shown as current (PLAN.md §52.4, §52.11; release 2.1.0).
    Only the shape is asked: a value that a later validation would refuse does not stop a published set."""
    if not isinstance(params, dict):
        return "it is not a rule set"
    missing, removed = [], []
    try:
        RuleParams.model_validate(params)
    except ValidationError as e:
        for err in e.errors():
            path = ".".join(str(p) for p in err["loc"]).replace("schema_", "schema")
            if err["type"] == "missing":
                missing.append(path)
            elif err["type"] == "extra_forbidden":
                removed.append(path)
    bands = (params.get("ratioRoles") or {}).get("bands") if isinstance(params.get("ratioRoles"), dict) else None
    if not bands and "ratioRoles.bands" not in missing:                     # an empty list staffs no shared role
        missing.append("ratioRoles.bands")
    parts = ([f"it has no {', '.join(missing)}"] if missing else []) + \
            ([f"it carries {', '.join(removed)}, which the rules no longer have"] if removed else [])
    return " and ".join(parts) or None


def flatten(params: dict, prefix: str = "") -> dict:
    """Every leaf of the document by dotted path; lists are indexed."""
    out = {}
    items = params.items() if isinstance(params, dict) else enumerate(params)
    for k, v in items:
        path = f"{prefix}{k}"
        if isinstance(v, (dict, list)):
            out.update(flatten(v, path + "."))
        else:
            out[path] = v
    return out


def diff(before: dict | None, after: dict) -> list[dict]:
    """The leaves that differ, with their workbook id where one exists."""
    a, b = flatten(before or {}), flatten(after)
    changes = []
    for path in sorted(a.keys() | b.keys()):
        if a.get(path) != b.get(path):
            pid = INDEX_BY_PATH.get(path, (None, None, None))[0]
            changes.append({"path": path, "id": pid, "before": a.get(path), "after": b.get(path)})
    return changes


def _label(path: str) -> str:
    pid = INDEX_BY_PATH.get(path, (None,))[0]
    return f"{pid} ({path})" if pid else path


def validate(params: dict, *, rates: dict, gsim_platforms: set[str], gsim_roles: set[str]) -> list[dict]:
    """The publish validation of document 10 §4.1, as a list of failures (empty when valid).
    `rates` is the rate card the rule set is published against: staffing_role → rate."""
    failures = shape_failures(params)
    if failures:
        return failures

    def fail(path, text):
        failures.append({"path": path, "id": INDEX_BY_PATH.get(path, (None,))[0], "text": text})

    leaves = flatten(params)
    for path, value in leaves.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if value < 0:
            fail(path, f"{_label(path)} is {value}; every number is 0 or more.")
        leaf = path.rsplit(".", 1)[-1]
        if (leaf.endswith("Pct") or path.startswith("contingencyPct.")) and not (0 <= value <= (2 if leaf == "changeManagementPct" else 1)):
            fail(path, f"{_label(path)} is {value}; a percentage is between 0 and 1" + (" (up to 2 for the Change Management share)." if leaf == "changeManagementPct" else "."))
    # the hours parameters are stored and banded at numeric(10,2): more decimals cannot be kept (code review C-1)
    for path in HOUR_PATHS:
        value = leaves.get(path)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and Decimal(str(value)) != Decimal(str(value)).quantize(Decimal("0.01")):
            fail(path, f"{_label(path)} is {value}; hours are kept to 2 decimal places.")
    r = params["rounding"]
    if r["step"] <= 0:
        fail("rounding.step", f"P3 (rounding.step) is {r['step']}; the step must be greater than 0.")
    if r["min"] > r["max"]:
        fail("rounding.min", f"P4 (rounding.min) {r['min']} is above P5 (rounding.max) {r['max']}.")
    # ---- PLAN.md §52.10 row 2: what the engine divides by, and what must be a whole number ----
    t = params["time"]
    if t["hoursPerFteWeek"] <= 0:
        fail("time.hoursPerFteWeek", f"P1 (time.hoursPerFteWeek) is {t['hoursPerFteWeek']}; it must be greater than 0.")
    if t["sprintLengthWeeks"] < 1 or t["sprintLengthWeeks"] != int(t["sprintLengthWeeks"]):
        fail("time.sprintLengthWeeks", f"P2 (time.sprintLengthWeeks) is {t['sprintLengthWeeks']}; it must be a whole number of 1 or more.")
    if r["min"] <= 0:
        fail("rounding.min", f"P4 (rounding.min) is {r['min']}; it must be greater than 0.")
    if r["max"] > t["hoursPerFteWeek"]:
        fail("rounding.max", f"P5 (rounding.max) {r['max']} is above P1 (time.hoursPerFteWeek) {t['hoursPerFteWeek']}.")
    p16 = params["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"]
    if p16 <= 0:
        fail("scopedRoles.dataArchitectAssessmentHrsPerWeek", f"P16 (scopedRoles.dataArchitectAssessmentHrsPerWeek) is {p16}; it must be greater than 0.")
    ph = params["phases"]
    for name, value in ph.items():
        if value != int(value):
            fail(f"phases.{name}", f"{_label('phases.' + name)} is {value}; weeks and sprint thresholds are whole numbers.")
    if ph["trainingSmallMaxSprints"] > ph["trainingLargeMinSprints"]:
        fail("phases.trainingSmallMaxSprints", f"P29 (phases.trainingSmallMaxSprints) {ph['trainingSmallMaxSprints']} is above P31 "
             f"(phases.trainingLargeMinSprints) {ph['trainingLargeMinSprints']}.")
    # ---- the shared-role bands (PLAN.md §52.3) ----
    bands = params["ratioRoles"]["bands"]
    if not bands:
        fail("ratioRoles.bands", "ratioRoles.bands is empty; the shared roles need at least one value.")
    if any(b <= 0 for b in bands):
        fail("ratioRoles.bands", f"ratioRoles.bands is {bands}; every value must be greater than 0.")
    if any(b <= a for a, b in zip(bands, bands[1:])):
        fail("ratioRoles.bands", f"ratioRoles.bands is {bands}; the values must be ascending, each above the one before.")
    if any(Decimal(str(b)) != Decimal(str(b)).quantize(Decimal("0.01")) for b in bands):
        fail("ratioRoles.bands", f"ratioRoles.bands is {bands}; hours are kept to 2 decimal places.")
    if bands and max(bands) > r["max"]:      # a shared role is one person, and one person is capped at P5 (PLAN.md §52.2)
        fail("ratioRoles.bands", f"ratioRoles.bands is {bands}; its highest value is above P5 (rounding.max) {r['max']}.")
    ladder = params["builderLadder"]
    if not ladder:
        fail("builderLadder", "The builder ladder is empty.")
    for i, rung in enumerate(ladder):
        if rung["builders"] < 1:
            fail(f"builderLadder.{i}.builders", f"Rung {i + 1} has {rung['builders']} builders; every rung has at least 1.")
        if i == 0 and rung["builders"] != 1:
            fail("builderLadder.0.builders", f"Rung 1 has {rung['builders']} builders; the ladder starts at 1 builder.")
        if i and rung["builders"] != ladder[i - 1]["builders"] + 1:
            fail(f"builderLadder.{i}.builders", f"Rung {i + 1} has {rung['builders']} builders after {ladder[i - 1]['builders']}; "
                 "the builders are consecutive, one more on each rung.")
        if rung["maxSprints"] is not None and rung["maxSprints"] < 1:
            fail(f"builderLadder.{i}.maxSprints", f"Rung {i + 1} ends at {rung['maxSprints']} sprints; a rung's maximum is at least 1.")
        if rung["maxSprints"] is not None and i == len(ladder) - 1:
            fail(f"builderLadder.{i}.maxSprints", f"Rung {i + 1} ends at {rung['maxSprints']} sprints; the last rung is open-ended (no maximum).")
        if i and (rung["builders"] <= ladder[i - 1]["builders"] or rung["minSprints"] < ladder[i - 1]["minSprints"]):
            fail(f"builderLadder.{i}", f"Rung {i + 1} is not above rung {i}: the ladder ascends in builders and in sprints.")
        if rung["maxSprints"] is None and i != len(ladder) - 1:
            fail(f"builderLadder.{i}.maxSprints", f"Rung {i + 1} has no maximum; only the last rung may be open-ended.")
        if rung["maxSprints"] is not None and rung["maxSprints"] < rung["minSprints"]:
            fail(f"builderLadder.{i}.maxSprints", f"Rung {i + 1} ends at {rung['maxSprints']} sprints, before it starts at {rung['minSprints']}.")
    s = params["size"]
    if s["smallBelowHours"] > s["mediumUpToHours"]:
        fail("size.smallBelowHours", f"P17 (size.smallBelowHours) {s['smallBelowHours']} is above P18 (size.mediumUpToHours) {s['mediumUpToHours']}.")
    lm = params["locationMap"]
    if set(lm.keys()) != set(LOCATIONS):
        missing = sorted(set(LOCATIONS) - set(lm.keys()))
        extra = sorted(set(lm.keys()) - set(LOCATIONS))
        fail("locationMap", "The location map must have exactly Onshore, Nearshore and Offshore"
             + (f"; missing {', '.join(missing)}" if missing else "") + (f"; unexpected {', '.join(extra)}" if extra else "") + ".")
    priced_as = params["staffing"]["pricedAs"]
    for key, role in params["staffing"]["roleNames"].items():
        priced = priced_as.get(role, role)
        if priced not in rates:
            fail(f"staffing.roleNames.{key}", f"The staffed role {role!r}" + (f" (priced as {priced!r})" if priced != role else "")
                 + " has no rate in the rate card.")
    for loc, lanes in lm.items():
        for lane_key, lane in (lanes.items() if isinstance(lanes, dict) else []):
            if priced_as.get(lane, lane) not in rates:
                fail(f"locationMap.{loc}.{lane_key}", f"The {loc} lane role {lane!r} has no rate in the rate card.")
    canonical = params["platforms"]["canonical"]
    for name in sorted(gsim_platforms - set(canonical)):
        fail("platforms.canonical", f"The library Platform {name!r} is not in the canonical platform list.")
    # PLAN.md §52.6 row 2: the engine matches a platform on its key, so two canonical platforms that
    # differ only in case or spacing are one platform to it
    by_key: dict[str, str] = {}
    for name in canonical:
        k = match_key(name)
        if k in by_key:
            fail("platforms.canonical", f"The canonical platforms {by_key[k]!r} and {name!r} are the same platform once case and spacing are set aside.")
        else:
            by_key[k] = name
    aliases = params["platforms"]["aliases"]
    for alias, target in aliases.items():
        if alias != alias.lower() or alias != re.sub(r"\s+", " ", alias).strip():
            fail(f"platforms.aliases.{alias}", f"The alias {alias!r} must be lower-case with single spaces.")
        if target not in canonical:
            fail(f"platforms.aliases.{alias}", f"The alias {alias!r} maps to {target!r}, which is not a canonical platform.")
        elif match_key(alias) in by_key and by_key[match_key(alias)] != target:
            fail(f"platforms.aliases.{alias}", f"The alias {alias!r} maps to {target!r} but is the name of the platform {by_key[match_key(alias)]!r}.")
    # PLAN.md §52.6 row 1: the engine compares key(canonical platform) with key(P40), so the label
    # must itself be a canonical platform on the key. An alias is refused: it would pass here and
    # match no platform in the engine, which is the defect this rule removes.
    mule = params["platformLabels"]["mulesoft"]
    if not mule.strip():
        fail("platformLabels.mulesoft", "P40 (platformLabels.mulesoft) is empty.")
    elif match_key(mule) not in by_key:
        fail("platformLabels.mulesoft", f"P40 (platformLabels.mulesoft) is {mule!r}, which is not a canonical platform"
             + (" (an alias cannot be the label; use the platform's own name)." if match_key(mule) in aliases else "."))
    seen_roles: dict[str, str] = {}

    def distinct(path, label):
        k = match_key(label)
        if not k:
            fail(path, f"{_label(path)} is empty.")
        elif k in seen_roles:
            fail(path, f"{_label(path)} is {label!r}, the same role as {seen_roles[k]} once case and spacing are set aside.")
        else:
            seen_roles[k] = f"{_label(path)} {label!r}"

    for key, label in params["scopeRoleLabels"].items():
        distinct(f"scopeRoleLabels.{key}", label)
        if label not in gsim_roles:
            fail(f"scopeRoleLabels.{key}", f"{_label('scopeRoleLabels.' + key)} is {label!r}, which is not a library role.")
    return failures


def placeholder_warnings(seeded: dict | None, params: dict, change_note: str | None) -> list[dict]:
    """RULES_WARNING (document 10 §4.1): a placeholder parameter that moved from the seeded
    value without the change note mentioning it. Never blocks."""
    if not seeded:
        return []
    note = (change_note or "").lower()
    warnings = []
    for pid, path, label, _group in PARAMETER_INDEX:
        if pid not in PLACEHOLDERS:
            continue
        before, after = flatten(seeded).get(path), flatten(params).get(path)
        if before != after and pid.lower() not in note and path.rsplit(".", 1)[-1].lower() not in note:
            warnings.append({"code": "RULES_WARNING", "id": pid, "path": path,
                             "text": f"{pid} ({label}) is a placeholder the rule owner has not confirmed; it moves from {before} to {after} "
                                     f"and the change note does not mention it."})
    return warnings


def next_version(current: str) -> str:
    """Minor +1 of a semantic version (`v2.0.0` → `v2.1.0`); major only by migration."""
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", current or "")
    if not m:
        return "v2.0.0"
    return f"v{m.group(1)}.{int(m.group(2)) + 1}.0"
