"""The rule set as a validated document (handoff_v2/docs/10 §4.1).

`RuleParams` is the shape every draft must have before it is saved (TRD-V2-ADM-002); `validate`
adds the rules a shape cannot express — ranges, the ladder's order, the rate card and the
library — and returns the failures the API reports as `RULES_INVALID`. `PARAMETER_INDEX` names
each value's workbook cell (P1–P40, Calc E87 and I90) for the console, and marks the seven
placeholders the rule owner has still to confirm (document 08 OI-1).

This module lives outside `app.engine` on purpose: the engine holds no numeric literal but 0
and 1, and a validator has bounds to state.
"""
import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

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
    ("builderLadder", "Builder ladder", "Parameters A48:C50"),
    ("locationMap", "Location staffing", "Parameters A55:C57"),
    ("staffing", "Staffed role names and priced-as", "decisions RC, MS"),
    ("platforms", "Platforms and aliases", "document 11 §3"),
]
INDEX_BY_PATH = {path: (pid, label, group) for pid, path, label, group in PARAMETER_INDEX}
HOUR_PATHS = ("time.hoursPerFteWeek", "rounding.step", "rounding.min", "rounding.max", "ratioRoles.solutionArchitectMinPlatformHours",
              "fixedRoles.principalLowHrsPerWeek", "fixedRoles.technicalDirectorLowHrsPerWeek", "fixedRoles.mediumHrsPerWeek",
              "fixedRoles.highHrsPerWeek", "scopedRoles.dataArchitectAssessmentHrsPerWeek", "size.smallBelowHours", "size.mediumUpToHours")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Time(_Strict):
    hoursPerFteWeek: float
    sprintLengthWeeks: float


class Rounding(_Strict):
    step: float
    min: float
    max: float


class BuildRoles(_Strict):
    postBuildPct: float


class RatioRoles(_Strict):
    businessAnalystPct: float
    projectManagerPct: float
    solutionArchitectPct: float
    solutionArchitectMinPlatformHours: float
    offshoreQaPct: float
    dataArchitectMulesoftPct: float
    changeManagementPct: float


class FixedRoles(_Strict):
    principalLowHrsPerWeek: float
    technicalDirectorLowHrsPerWeek: float
    mediumHrsPerWeek: float
    highHrsPerWeek: float


class ScopedRoles(_Strict):
    dataArchitectAssessmentHrsPerWeek: float


class Size(_Strict):
    smallBelowHours: float
    mediumUpToHours: float


class ContingencyPct(_Strict):
    Low: float
    Medium: float
    High: float


class Phases(_Strict):
    preKickoffWeeks: float
    preKickoffWeeksNewLogoHigh: float
    discoveryMinWeeks: float
    sprint0Threshold: float
    sprint0Weeks: float
    sprint0WeeksLarge: float
    uatExtraWeeksHigh: float
    trainingSmallMaxSprints: float
    trainingSmallWeeks: float
    trainingLargeMinSprints: float
    trainingLargeWeeks: float
    trainingMidWeeks: float
    goLiveWeeks: float
    postGoLiveWeeks: float


class ScopeRoleLabels(_Strict):
    developer: str
    consultant: str
    changeManagement: str
    dataArchitect: str


class PlatformLabels(_Strict):
    mulesoft: str


class Rung(_Strict):
    builders: int
    minSprints: int
    maxSprints: int | None


class Lanes(_Strict):
    developerLane: str
    consultantLane: str


class RoleNames(_Strict):
    principal: str
    technicalDirector: str
    projectManager: str
    businessAnalyst: str
    solutionArchitect: str
    offshoreQa: str
    dataArchitect: str
    changeManagement: str


class Staffing(_Strict):
    roleNames: RoleNames
    pricedAs: dict[str, str]
    solutionArchitectScopeLabels: list[str]


class Platforms(_Strict):
    canonical: list[str]
    aliases: dict[str, str]


class RuleParams(_Strict):
    # "schema" shadows a BaseModel attribute, so the document key is carried by an alias
    schema_: int = Field(alias="schema")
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
    ladder = params["builderLadder"]
    if not ladder:
        fail("builderLadder", "The builder ladder is empty.")
    for i, rung in enumerate(ladder):
        if rung["builders"] < 1:
            fail(f"builderLadder.{i}.builders", f"Rung {i + 1} has {rung['builders']} builders; every rung has at least 1.")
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
    for alias, target in params["platforms"]["aliases"].items():
        if alias != alias.lower() or alias != re.sub(r"\s+", " ", alias).strip():
            fail(f"platforms.aliases.{alias}", f"The alias {alias!r} must be lower-case with single spaces.")
        if target not in canonical:
            fail(f"platforms.aliases.{alias}", f"The alias {alias!r} maps to {target!r}, which is not a canonical platform.")
    for key, label in params["scopeRoleLabels"].items():
        if label not in gsim_roles:
            fail(f"scopeRoleLabels.{key}", f"{_label('scopeRoleLabels.' + key)} is {label!r}, which is not a library role.")
    for i, label in enumerate(params["staffing"]["solutionArchitectScopeLabels"]):
        if label not in gsim_roles:
            fail(f"staffing.solutionArchitectScopeLabels.{i}", f"The Solution Architect scope label {label!r} is not a library role.")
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
