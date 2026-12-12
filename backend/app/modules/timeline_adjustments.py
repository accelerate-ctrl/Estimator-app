"""The timeline adjusted by hand (PLAN.md §72; approved 2026-12-12).

The rules calculate the timeline from the scope and the four settings, as always. The estimator
may then lengthen or shorten a phase: a revision holds, for each adjusted phase, its whole
difference from the calculated timeline (estimate.timeline_adjustment: `delta_weeks`, and on Build
`delta_sprints`, in sprints of the rule set's sprint length). The differences are given to the
engine as an optional input; it lays them over the calculated phases and builds the staffing plan
on the adjusted ones, by the rules as they are. No rule is changed by an adjustment.

This module reads the saved adjustments, says whether the calculated timeline can take them (a
phase is never below zero weeks; Build, where there is one, is never below one sprint; the project
is never without a week), and states what they did: the calculated figures beside the adjusted
ones, kept with the run and served as `full_estimate.adjustments.timeline`.
"""
from ..engine.facts import number
from ..engine.timeline import PHASE_KEYS, PHASE_LABELS, whole

BUILD = "build"
TOTAL_FIELDS = ("staffed_hours", "revenue", "contingency", "revenue_with_contingency", "cost")


def rows_of(db, revision_id) -> list[dict]:
    """The revision's timeline adjustments, in the order of the phases."""
    rows = db.execute(
        "SELECT phase_key AS phase, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at "
        "FROM estimate.timeline_adjustment WHERE revision_id = %s", (revision_id,)).fetchall()
    return sorted(rows, key=lambda r: PHASE_KEYS.index(r["phase"]))


def engine_input(rows) -> dict:
    """The adjustments as the engine takes them: {phase key: {delta_weeks, delta_sprints}}."""
    return {r["phase"]: {"delta_weeks": int(r["delta_weeks"] or 0), "delta_sprints": int(r["delta_sprints"] or 0)} for r in rows}


def _weeks(n) -> str:
    return f"{n} {'week' if abs(int(n)) == 1 else 'weeks'}"


def _signed(n) -> str:
    return f"+{n}" if n > 0 else f"−{abs(n)}"


def adjusted_weeks(calculated, row: dict, params: dict) -> int:
    """The weeks a phase would have with this adjustment: calculated + delta_weeks + delta_sprints × P2."""
    return calculated.weeks + int(row["delta_weeks"] or 0) + int(row["delta_sprints"] or 0) * whole(params["time"]["sprintLengthWeeks"])


def problem_of(calculated_phases, row: dict, params: dict) -> dict | None:
    """Why the calculated timeline cannot take this adjustment, as the refusal to raise (status_code and detail
    {code, rule, …}), or None when it can."""
    phase = row["phase"]
    by_key = {p.key: p for p in calculated_phases}
    if phase not in by_key:
        return dict(status_code=422, detail={"code": "UNKNOWN_PHASE", "rule": f"There is no phase {phase!r}. The phases are: {', '.join(PHASE_KEYS)}.", "phases": list(PHASE_KEYS)})
    if int(row["delta_sprints"] or 0) and phase != BUILD:
        return dict(status_code=422, detail={"code": "SPRINTS_ON_BUILD_ONLY",
                "rule": f"Sprints are adjusted on Build only. Change {PHASE_LABELS[phase]} in weeks (delta_weeks)."})
    calculated = by_key[phase]
    weeks = adjusted_weeks(calculated, row, params)
    sprint_len = whole(params["time"]["sprintLengthWeeks"])
    if phase == BUILD and calculated.weeks == 0:
        return dict(status_code=422, detail={"code": "NO_BUILD_TO_ADJUST",
                "rule": "This estimate has no build hours in scope, so it has no Build phase to lengthen or shorten."})
    if phase == BUILD and weeks < sprint_len:
        return dict(status_code=422, detail={"code": "BUILD_BELOW_ONE_SPRINT",
                "rule": f"Build cannot be shorter than one sprint ({_weeks(sprint_len)}). The rules calculate {_weeks(calculated.weeks)} "
                        f"for it, so the most that can be taken off is {_weeks(calculated.weeks - sprint_len)}.",
                "calculated_weeks": calculated.weeks, "lowest_weeks": sprint_len})
    if weeks < 0:
        return dict(status_code=422, detail={"code": "PHASE_BELOW_ZERO",
                "rule": f"{calculated.label} cannot be below zero weeks. The rules calculate {_weeks(calculated.weeks)} for it, "
                        f"so the most that can be taken off is {_weeks(calculated.weeks)}.",
                "calculated_weeks": calculated.weeks, "lowest_weeks": 0})
    return None


def empty_problem(calculated_phases, rows, params: dict) -> dict | None:
    """The project must keep at least one week."""
    by = {r["phase"]: r for r in rows}
    total = sum(adjusted_weeks(p, by[p.key], params) if p.key in by else p.weeks for p in calculated_phases)
    if total < 1:
        return dict(status_code=422, detail={"code": "TIMELINE_EMPTY", "rule": "The project cannot be left without a single week. Keep at least one phase."})
    return None


def usable(calculated_phases, rows, params: dict) -> tuple[list[dict], list[dict]]:
    """The saved adjustments the calculated timeline can take, and those it cannot (a later change of scope
    or of the rules shortened it under them): the second list is dropped and reported by the caller, each
    with the code and the sentence that says why."""
    kept, dropped = [], []
    for row in rows:
        problem = problem_of(calculated_phases, row, params)
        if problem:
            dropped.append({"phase": row["phase"], "delta_weeks": row["delta_weeks"], "delta_sprints": row["delta_sprints"],
                            "reason": problem["detail"]["code"], "rule": problem["detail"]["rule"]})
        else:
            kept.append(row)
    if kept and empty_problem(calculated_phases, kept, params):
        problem = empty_problem(calculated_phases, kept, params)
        dropped += [{"phase": r["phase"], "delta_weeks": r["delta_weeks"], "delta_sprints": r["delta_sprints"],
                     "reason": problem["detail"]["code"], "rule": problem["detail"]["rule"]} for r in kept]
        kept = []
    return kept, dropped


def limits(calculated_phases, params: dict) -> dict:
    """For each phase: the weeks the rules calculate and the fewest it can be adjusted to (None: not adjustable)."""
    sprint_len = whole(params["time"]["sprintLengthWeeks"])
    return {p.key: {"calculated_weeks": p.weeks,
                    "lowest_weeks": (None if p.weeks == 0 else sprint_len) if p.key == BUILD else 0} for p in calculated_phases}


def summary(calculated, result, rows) -> dict:
    """What the adjustments did: the calculated timeline and its totals (`calculated`, the engine on the same
    lines without them) beside the adjusted ones (`result`), phase by phase, with the reasons as entered."""
    t = result.timeline
    reasons = {r["phase"]: r["reason"] for r in rows}
    out = {
        "base_total_weeks": t["calculated_total_weeks"], "total_weeks": t["total_weeks"],
        "base_build_weeks": t["calculated_build_weeks"], "build_weeks": t["build_weeks"],
        "base_sprints": t["calculated_sprints"], "sprints": t["sprints"],
        "phases": [{"phase": p["key"], "label": p["label"], "calculated_weeks": p["calculated_weeks"], "weeks": p["weeks"],
                    "delta_weeks": p["delta_weeks"], "delta_sprints": p["delta_sprints"] if p["key"] == BUILD else None,
                    "reason": reasons.get(p["key"])} for p in t["phases"]],
        # the same scope on the calculated timeline, by the rules alone
        "rule_totals": {k: number(calculated.totals[k]) for k in TOTAL_FIELDS},
    }
    return out


def sentence(tl: dict) -> str:
    """The adjustment in one sentence, for the check and the export: 'Build +2 weeks (1 sprint), UAT −1 week; 21 weeks in place of 20'."""
    parts = []
    for p in tl["phases"]:
        moved = p["weeks"] - p["calculated_weeks"]
        part = f"{p['label']} {_signed(moved)} {'week' if abs(moved) == 1 else 'weeks'}"
        if p.get("delta_sprints"):
            part += f" ({_signed(p['delta_sprints'])} {'sprint' if abs(p['delta_sprints']) == 1 else 'sprints'})"
        parts.append(part)
    return f"{', '.join(parts)}; {_weeks(tl['total_weeks'])} in place of {tl['base_total_weeks']}"


def check(tl: dict) -> dict:
    return {"source": "adjustment", "code": "TIMELINE_ADJUSTED", "lines": [],
            "text": f"The timeline was adjusted by hand: {sentence(tl)}."}


def combined(staffing: dict | None, timeline: dict | None) -> dict | None:
    """`full_estimate.adjustments`: the staffing summary (PLAN.md §52.16) with the timeline's under `timeline`."""
    if not timeline:
        return staffing
    return {**(staffing or {}), "timeline": timeline}


def with_calculated(phases: list[dict], adjustments: dict | None) -> list[dict]:
    """The phases of a payload: on an adjusted timeline each carries `calculated_weeks`, what the rules gave it."""
    tl = (adjustments or {}).get("timeline")
    if not tl:
        return phases
    was = {p["phase"]: p["calculated_weeks"] for p in tl["phases"]}
    return [{**p, "calculated_weeks": was.get(p["key"], p["weeks"])} for p in phases]
